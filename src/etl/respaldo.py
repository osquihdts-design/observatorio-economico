"""Respaldo con la web publicada: si una fuente falla, se conserva el último dato bueno.

En GitHub Actions la base de datos empieza vacía cada día. Sin esto, un indicador cuya fuente no responde
desaparecería de la web hasta la siguiente actualización. Aquí se recupera lo que la web ya tenía publicado,
solo para los indicadores que se han quedado sin ningún dato: lo recién descargado nunca se toca.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Callable

from .. import config
from ..connectors.base import Observacion
from . import storage


def _observaciones(fila: dict, puntos: list) -> list[Observacion]:
    """Rehace las observaciones de un país. El resumen publicado solo trae el estado del último dato."""
    return [Observacion(
        date=date.fromisoformat(fecha), indicator_id=fila["indicador"], indicator_name=fila["nombre"],
        country_code=fila["pais"], country_name=fila["pais_nombre"], value=valor, unit=fila["unidad"],
        frequency=fila["frecuencia"], source=fila["fuente"], series_code=fila["codigo"],
        status=fila["estado"] if fecha == fila["fecha"] else None,
        last_updated=datetime.fromisoformat(fila["actualizado"]),
    ) for fecha, valor in puntos if valor is not None]


def completar(leer: Callable[[str], dict | None]) -> list[str]:
    """Recupera lo que falta con `leer(ruta)`, que da un JSON de la web publicada (o None).

    Devuelve los identificadores de los indicadores recuperados.
    """
    if not storage.leer_calendario("0000-01-01"):
        storage.guardar_calendario((leer("api/calendario.json") or {}).get("eventos", []))

    presentes = storage.disponibles()
    faltan = [i["id"] for i in config.todos_los_indicadores() if i["id"] not in presentes]
    if not faltan:
        return []
    filas = (leer("api/resumen.json") or {}).get("filas", [])
    recuperados = []
    for ind in faltan:
        series = leer(f"api/series/{ind}.json") or {}
        obs = [o for f in filas if f["indicador"] == ind for o in _observaciones(f, series.get(f["pais"], []))]
        if obs:
            storage.guardar(obs)
            recuperados.append(ind)
    return recuperados
