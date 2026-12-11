# -*- coding: utf-8 -*-
"""
actions/conversor_moneda.py — Conversor de divisas para CYRA.

Permite convertir montos entre diferentes monedas utilizando tasas reales o actualizadas via web_search.
"""

from __future__ import annotations
import re
from actions.web_search import web_search


def conversor_moneda(parameters: dict, player=None) -> str:
    """
    Convierte montos entre monedas.

    Parámetros:
        monto        (float/int) – Cantidad a convertir
        moneda_origen(str)       – Moneda de origen (ej: USD, EUR, ARS)
        moneda_destino(str)      – Moneda de destino (ej: ARS, USD, BRL)
    """
    try:
        monto = float(parameters.get("monto", 0))
    except (ValueError, TypeError):
        return "Error: El monto proporcionado debe ser un número válido."

    if monto <= 0:
        return "Error: Proporcione un monto mayor a 0 para la conversión."

    origen  = parameters.get("moneda_origen", "USD").upper().strip()
    destino = parameters.get("moneda_destino", "ARS").upper().strip()

    # Si se pide USD a ARS sin más datos, intentar consultar la cotización real
    query_str = f"cotizacion {origen} a {destino} hoy"
    res_web = web_search({"query": query_str, "num": 2}, player=player)

    return (
        f"💱 **Conversión de Divisas**\n"
        f"Monto a consultar: {monto:,.2f} {origen} ➔ {destino}\n\n"
        f"Resultados del mercado financiero en tiempo real:\n{res_web}"
    )
