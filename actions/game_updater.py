"""actions/game_updater.py — Gestor de actualización y verificación de juegos (Steam / Epic)."""
from __future__ import annotations


def game_updater(parameters: dict = None, player=None, speak=None) -> str:
    """Gestor de actualización de juegos (stub sin integración con clientes)."""
    params = parameters or {}
    action = str(params.get("action") or "check").lower()
    game = str(params.get("game") or "").strip()
    target = game or "juegos instalados"
    return (
        f"Actualizador de juegos ({action}) no implementado: "
        f"no hay integración con Steam o Epic para {target}."
    )
