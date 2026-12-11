# -*- coding: utf-8 -*-
"""Handler del módulo Instagram / redes sociales (carga perezosa).

Sprint 4 — Adopción de `@cyra_tool` (Camino 1).
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTAS.
# ---------------------------------------------------------------------------
def social_media(parameters: dict, player=None, speak=None):
    from actions.social_media import social_media as _impl
    return _impl(parameters, player=player)


def tiktok_analyzer(parameters: dict, player=None, speak=None):
    from actions.tiktok_analyzer import tiktok_analyzer as _impl
    return _impl(parameters, player=player)


# ---------------------------------------------------------------------------
# v2 — adoptadas con @cyra_tool.
# ---------------------------------------------------------------------------
def _social_media_v2_impl(action: str = "status", content: str = "",
                           image_path: str = "", reply_to: str = "",
                           scheduled_time: str = "") -> dict:
    """Publica o gestiona contenido en redes sociales.

    Args:
        action: "status" | "post" | "story" | "reel" | "analytics".
        content: texto del post.
        image_path: ruta local de la imagen (opcional).
        reply_to: id de comentario o mensaje a responder.
        scheduled_time: ISO8601 para scheduling futuro.
    """
    from actions.social_media import social_media as _legacy
    params: dict = {"action": action or "status"}
    if content:
        params["content"] = content
    if image_path:
        params["image_path"] = image_path
    if reply_to:
        params["reply_to"] = reply_to
    if scheduled_time:
        params["scheduled_time"] = scheduled_time
    out = _legacy(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _tiktok_analyzer_v2_impl(username: str = "", video_url: str = "",
                              metric: str = "engagement") -> dict:
    """Analiza métricas de TikTok para un usuario o video.

    Args:
        username: handle sin @.
        video_url: URL completa de un TikTok específico.
        metric: "engagement" | "views" | "followers_growth" | "all".
    """
    from actions.tiktok_analyzer import tiktok_analyzer as _legacy
    params = {"metric": metric}
    if username:
        params["username"] = username
    if video_url:
        params["video_url"] = video_url
    out = _legacy(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


try:
    from core.tool_decorators import cyra_tool

    social_media_v2 = cyra_tool(
        name="social_media_v2",
        description=(
            "Publica o gestiona contenido en redes sociales (Instagram, "
            "Facebook, Twitter/X). Acciones: status, post, story, reel, "
            "analytics. Soporta scheduling."
        ),
        permissions=["network", "filesystem"],
        latency_hint="medium",
        requires_secrets=["instagram_access_token"],
        dry_run_safe=True,
    )(_social_media_v2_impl)

    tiktok_analyzer_v2 = cyra_tool(
        name="tiktok_analyzer_v2",
        description=(
            "Analiza métricas de TikTok (engagement, views, followers) "
            "para un usuario o video específico."
        ),
        permissions=["network"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_tiktok_analyzer_v2_impl)

except Exception:  # noqa: BLE001
    social_media_v2 = _social_media_v2_impl
    tiktok_analyzer_v2 = _tiktok_analyzer_v2_impl
