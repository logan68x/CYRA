# -*- coding: utf-8 -*-
"""Handler del módulo CYRA Retrato Vivo (carga perezosa).

Sprint 4 — Adopción de `@cyra_tool` (Camino 1).
"""
from __future__ import annotations


# Legacy — ya arreglada para aceptar dict posicional (Sprint 3 fix).
def cyra_portrait_status(parameters: dict = None, player=None, speak=None):
    """Devuelve el estado actual del retrato vivo.

    Acepta tanto la firma CYRA clásica (parameters: dict) como kwargs.
    """
    from config.portrait_module import status
    return status()


def _cyra_portrait_status_v2_impl(detail: bool = False) -> dict:
    """Wrapper moderno que devuelve dict y permite pedir más detalle.

    Args:
        detail: si True, devuelve información adicional (versión del modelo,
                última actualización, etc.).
    """
    from config.portrait_module import status
    base = status()
    if not isinstance(base, dict):
        return {"ok": True, "data": base}
    if not detail:
        return {"ok": True, "data": base, "enabled": base.get("enabled", False)}
    return {"ok": True, **base}


try:
    from core.tool_decorators import cyra_tool
    cyra_portrait_status_v2 = cyra_tool(
        name="cyra_portrait_status_v2",
        description=(
            "Devuelve el estado del Retrato Vivo de CYRA. Si detail=True "
            "incluye versión del modelo y fecha de última actualización."
        ),
        permissions=[],
        latency_hint="fast",
        dry_run_safe=True,
    )(_cyra_portrait_status_v2_impl)
except Exception:  # noqa: BLE001
    cyra_portrait_status_v2 = _cyra_portrait_status_v2_impl
