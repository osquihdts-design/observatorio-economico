"""Si una fuente falla, se conserva lo último publicado en la web sin tocar lo recién descargado."""
import json
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from unittest import mock

from src import config, novedades
from src.etl import respaldo, storage
from tests.base_temporal import ConBaseTemporal

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import publicar_web  # noqa: E402
import verificar_datos  # noqa: E402


class Respaldo(ConBaseTemporal):
    def setUp(self):
        super().setUp()
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.web = Path(carpeta.name) / "_site"
        publicar_web.generar(self.web, leer=lambda ruta: None)  # la web de ayer, completa
        self.antes = storage.leer("paro")

    def leer(self, ruta):
        archivo = self.web / ruta
        return json.loads(archivo.read_text(encoding="utf-8")) if archivo.exists() else None

    def borrar(self, donde="1"):
        with closing(sqlite3.connect(self.ruta)) as con, con:
            con.execute(f"DELETE FROM observaciones WHERE {donde}")

    def test_recupera_lo_que_falta(self):
        self.borrar("indicator_id = 'paro'")
        self.assertEqual(respaldo.completar(self.leer), ["paro"])
        self.assertEqual(storage.leer("paro"), self.antes)

    def test_no_toca_lo_recien_descargado(self):
        with closing(sqlite3.connect(self.ruta)) as con, con:
            con.execute("UPDATE observaciones SET value = 99 WHERE indicator_id = 'paro'")
        self.assertEqual(respaldo.completar(self.leer), [])
        self.assertTrue(all(f["value"] == 99 for f in storage.leer("paro")))

    def test_lo_recuperado_no_es_novedad(self):
        self.borrar()
        respaldo.completar(self.leer)
        hoy = publicar_web.servidor.api_resumen({})["filas"]
        self.assertTrue(hoy)
        self.assertEqual(novedades.detectar(hoy, self.leer("api/resumen.json")["filas"]), [])

    def test_sin_web_publicada_no_falla(self):
        self.borrar("indicator_id = 'paro'")
        self.assertEqual(respaldo.completar(lambda ruta: None), [])


class FuenteCaida(ConBaseTemporal):
    def test_deja_de_preguntar_a_la_fuente_que_no_responde(self):
        caida = mock.Mock(side_effect=TimeoutError("sin respuesta"))
        ine = [({**i, "fuente": "INE"}, "ES", caida) for i in config.INE[:5]]
        bce = [({**config.BCE[0], "fuente": "BCE"}, "EA", lambda: None)]
        with mock.patch.object(verificar_datos, "tareas", lambda: ine + bce), mock.patch("builtins.print"):
            verificar_datos.main()
        self.assertEqual(caida.call_count, verificar_datos.FALLOS_SEGUIDOS)
        r = json.loads((config.CARPETA_DATOS / "verificacion.json").read_text(encoding="utf-8"))["resumen"]
        self.assertEqual((r["error_fuente"], r["sin_dato_oficial"]), (5, 1))
