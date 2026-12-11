# -*- coding: utf-8 -*-
"""modules/contexto-estudio/handler.py — Herramientas v2 de ContextModeRouter y estudio FSRS."""
from __future__ import annotations

from typing import Optional

MODULE_ID = "contexto-estudio"
MODULE_VERSION = "1.0.0"


def _context_mode_v2_impl(
    action: str = "status",
    mode: str = "",
    user_id: str = "default",
) -> dict:
    """Consulta o cambia el entorno activo de CYRA (`educativo`, `charlas`, `laboral`, `auto`)."""
    from core.context_modes import get_context_mode_router

    router = get_context_mode_router()
    act = str(action or "status").strip().lower()
    if act in {"set", "switch", "cambiar"}:
        res = router.set_manual_mode(mode, user_id=user_id)
        return {"ok": bool(res.get("ok")), **res}
    if act in {"advice", "consejos"}:
        return {
            "ok": True,
            "mode": router.get_mode(user_id),
            "advice": router.build_proactive_advice(user_id),
        }
    return {"ok": True, **router.get_status(user_id)}


def _study_srs_v2_impl(
    action: str = "due",
    topic: str = "",
    prompt: str = "",
    answer: str = "",
    card_id: Optional[int] = None,
    rating: int = 3,
    level: str = "intermedio",
    user_id: str = "default",
    limit: int = 5,
) -> dict:
    """Gestiona tarjetas de estudio con planificador de repeticion espaciada FSRS."""
    from core.context_modes import get_context_mode_router

    store = get_context_mode_router().study_store
    act = str(action or "due").strip().lower()
    if act in {"add", "create", "crear"}:
        if not topic or not prompt or not answer:
            return {"ok": False, "error": "Se requieren topic, prompt y answer para crear una tarjeta."}
        card = store.add_card(topic, prompt, answer, user_id=user_id, level=level)
        return {"ok": True, "card": card}
    if act in {"review", "repasar", "calificar"}:
        if card_id is None:
            return {"ok": False, "error": "Se requiere card_id para calificar."}
        return store.review_card(int(card_id), rating=int(rating or 3))
    if act in {"stats", "estadisticas"}:
        return {"ok": True, **store.stats(user_id)}
    cards = store.due_cards(user_id=user_id, limit=max(1, int(limit or 5)))
    return {"ok": True, "due": cards, "count": len(cards)}


try:
    from core.tool_decorators import cyra_tool

    context_mode_v2 = cyra_tool(
        name="context_mode_v2",
        description="Consulta o cambia el modo contextual de CYRA (educativo, charlas, laboral o auto) y obtiene consejos proactivos.",
        permissions=[],
        latency_hint="fast",
        dry_run_safe=True,
    )(_context_mode_v2_impl)

    study_srs_v2 = cyra_tool(
        name="study_srs_v2",
        description="Crea, consulta y califica tarjetas de estudio con repeticion espaciada FSRS.",
        permissions=[],
        latency_hint="fast",
        dry_run_safe=True,
    )(_study_srs_v2_impl)
except Exception:
    context_mode_v2 = _context_mode_v2_impl
    study_srs_v2 = _study_srs_v2_impl
