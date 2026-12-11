"""actions/accessibility_overlay.py — Capa de alto contraste y asistencia visual."""
from __future__ import annotations


def accessibility_overlay(parameters: dict = None, player=None, speak=None) -> str:
    params = parameters or {}
    mode = str(params.get("mode") or "high_contrast")
    return f"Overlay de accesibilidad ({mode}) no implementado en esta versión."
