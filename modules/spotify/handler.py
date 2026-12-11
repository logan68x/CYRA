# -*- coding: utf-8 -*-
"""Handler del módulo Spotify (carga perezosa).

Sprint 3 — Adopción de `@cyra_tool` con `requires_secrets`.

PATRÓN DESTACADO
================
Spotify es el caso de uso perfecto para `requires_secrets`: la tool no puede
ejecutarse sin credenciales OAuth. El decorador `@cyra_tool(..., requires_secrets=[...])`
valida automáticamente que el secreto esté configurado antes de invocar la
función, devolviendo un error legible sin tener que duplicar la validación
dentro de cada handler.

Si CYRA no tiene `spotify_client_id` configurado, `spotify_control_v2()` retorna:
    {"ok": False, "error": "missing_secrets: ['spotify_client_id']", ...}

Si lo tiene, delega a la implementación legacy intacta.
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTA.
# ---------------------------------------------------------------------------
def spotify_control(parameters: dict, player=None, speak=None):
    from actions.spotify_control import spotify_control as _impl
    return _impl(parameters, player=player)


# ---------------------------------------------------------------------------
# v2 — adoptada con @cyra_tool + requires_secrets.
# ---------------------------------------------------------------------------
def _spotify_control_v2_impl(action: str = "status",
                             query: str = "",
                             device: str = "",
                             uri: str = "",
                             volume: int = -1) -> dict:
    """Wrapper moderno del control de Spotify.

    Acciones comunes (delegadas a la implementación existente):
      - status: estado de reproducción actual
      - play / pause / next / previous: control básico
      - search <query>: busca tracks/albums/artists
      - play_uri <uri>: reproduce URI específico
      - volume <0-100>: ajusta volumen
      - devices: lista devices disponibles
    """
    from actions.spotify_control import spotify_control as _legacy
    params: dict = {"action": action or "status"}
    if query:
        params["query"] = query
    if device:
        params["device"] = device
    if uri:
        params["uri"] = uri
    if volume is not None and volume >= 0:
        params["volume"] = volume
    out = _legacy(params)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


try:
    from core.tool_decorators import cyra_tool
    spotify_control_v2 = cyra_tool(
        name="spotify_control_v2",
        description=(
            "Control de Spotify: status, play, pause, next, previous, search, "
            "play_uri, volume, devices. Requiere spotify_client_id configurado."
        ),
        permissions=["network"],
        latency_hint="medium",
        # Secretos REQUERIDOS — si faltan, el wrapper devuelve error sin ejecutar.
        requires_secrets=["spotify_client_id"],
        dry_run_safe=True,
    )(_spotify_control_v2_impl)
except Exception:  # noqa: BLE001
    spotify_control_v2 = _spotify_control_v2_impl
