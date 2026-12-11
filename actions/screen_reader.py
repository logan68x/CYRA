"""actions/screen_reader.py — Lector de pantalla y narración de elementos accesibles."""
from __future__ import annotations


def screen_reader(parameters: dict = None, player=None, speak=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "read").lower()
    return (
        f"Lector de pantalla ({action}) no implementado en este módulo; "
        "usá las funciones reales de accesibilidad del sistema."
    )
