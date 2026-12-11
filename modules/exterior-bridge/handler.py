# -*- coding: utf-8 -*-
"""modules/exterior-bridge/handler.py — Herramientas v2 de conectividad exterior MCP/A2A."""
from __future__ import annotations

MODULE_ID = "exterior-bridge"
MODULE_VERSION = "1.0.0"


def _exterior_status_v2_impl() -> dict:
    """Devuelve el estado del bus MCP, pares A2A y capacidades de voz en tiempo real."""
    from core.exterior_bridge import exterior_status

    return exterior_status()


def _a2a_dispatch_v2_impl(
    peer_id: str,
    message: str = "",
    action: str = "send",
    confirm_human: bool = False,
) -> dict:
    """Consulta la Agent Card o delega una tarea A2A a un agente externo autorizado."""
    from core.exterior_bridge import A2AClient

    client = A2AClient()
    act = str(action or "send").strip().lower()
    if act in {"card", "agent_card", "discover"}:
        return client.fetch_agent_card(peer_id)
    if not str(message or "").strip():
        return {"ok": False, "error": "Se requiere message para enviar una tarea A2A."}
    return client.send_task(peer_id, message, confirm_human=bool(confirm_human))


try:
    from core.tool_decorators import cyra_tool

    exterior_status_v2 = cyra_tool(
        name="exterior_status_v2",
        description="Consulta el estado de servidores MCP, pares A2A y pipeline de voz en tiempo real.",
        permissions=[],
        latency_hint="fast",
        dry_run_safe=True,
    )(_exterior_status_v2_impl)

    a2a_dispatch_v2 = cyra_tool(
        name="a2a_dispatch_v2",
        description="Descubre un agente compatible A2A o envia una tarea con confirmacion humana explicita.",
        permissions=["network"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_a2a_dispatch_v2_impl)
except Exception:
    exterior_status_v2 = _exterior_status_v2_impl
    a2a_dispatch_v2 = _a2a_dispatch_v2_impl
