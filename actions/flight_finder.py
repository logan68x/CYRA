# -*- coding: utf-8 -*-
"""
actions/flight_finder.py — Buscador de vuelos para CYRA.

Permite buscar vuelos o información de rutas aéreas utilizando la herramienta web_search
o APIs simuladas de viajes.
"""

from __future__ import annotations
from actions.web_search import web_search


def flight_finder(parameters: dict, player=None) -> str:
    """
    Busca opciones de vuelos según origen, destino y fecha.

    Parámetros:
        origin      (str) – Ciudad o aeropuerto de origen (ej: EZE, Buenos Aires)
        destination (str) – Ciudad o aeropuerto de destino (ej: MAD, Madrid)
        date        (str) – Fecha estimada de viaje (ej: 2026-10-15)
        passengers  (int) – Cantidad de pasajeros (default: 1)
    """
    origin      = parameters.get("origin", "").strip()
    destination = parameters.get("destination", "").strip()
    date        = parameters.get("date", "").strip()
    passengers  = parameters.get("passengers", 1)

    if not origin or not destination:
        return "Error: Se requiere al menos 'origin' (origen) y 'destination' (destino) para buscar vuelos."

    query_str = f"vuelos de {origin} a {destination}"
    if date:
        query_str += f" fecha {date}"

    search_res = web_search({"query": f"ofertas {query_str}", "num": 3}, player=player)

    return (
        f"✈️ **Búsqueda de Vuelos ({origin} ➔ {destination})**\n"
        f"📅 Fecha: {date if date else 'Sin fecha especificada'} | Pasajeros: {passengers}\n\n"
        f"Resultados web encontrados:\n{search_res}"
    )
