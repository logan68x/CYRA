# -*- coding: utf-8 -*-
"""Handler del módulo de mensajería (carga perezosa).

Sprint 4 — Adopción de `@cyra_tool` (Camino 1).

`send_message` delega en `actions.unified_communications`, mapeando los
parámetros históricos `receiver`/`message_text`.

Variantes:
  - `send_message(parameters)` — firma legacy, intacta.
  - `send_message_v2(...)`     — adoptada con `@cyra_tool`.
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTA.
# ---------------------------------------------------------------------------
def send_message(parameters: dict, player=None, speak=None):
    """Firma legacy — delega a actions.unified_communications."""
    from actions.unified_communications import unified_communications
    params = dict(parameters or {})
    if "recipient" not in params:
        params["recipient"] = params.get("receiver", "")
    if "message" not in params:
        params["message"] = params.get("message_text", "")
    return unified_communications(params, player=player)


# ---------------------------------------------------------------------------
# v2 — adoptada con @cyra_tool.
# ---------------------------------------------------------------------------
def _send_message_v2_impl(
    action: str = "send",
    recipient: str = "",
    message: str = "",
    channel: str = "telegram",
    sender_bot_token: str = "",
) -> dict:
    """Envía un mensaje por Telegram u otro canal soportado.

    Args:
        action:    "send" | "history" | "delete" (extensible).
        recipient: número, @username, chat_id o nombre de grupo.
        message:   cuerpo del mensaje.
        channel:   "telegram" (default) | futuro: "discord" | "slack".
        sender_bot_token: opcional; si no se pasa, usa el de config.
    """
    from actions.unified_communications import unified_communications
    params: dict = {"action": action, "platform": channel}
    if recipient:
        params["recipient"] = recipient
    if message:
        params["message"] = message
    token = sender_bot_token
    if not token and str(channel).lower() == "telegram":
        try:
            from core.config_registry import get_secret
            token = get_secret("telegram_bot_token", "") or ""
        except Exception:
            token = ""
    if token:
        params["token"] = token
    out = unified_communications(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


try:
    from core.tool_decorators import cyra_tool
    send_message_v2 = cyra_tool(
        name="send_message_v2",
        description=(
            "Envía un mensaje por Telegram (o Discord/Slack). Acepta action, "
            "recipient (numero/@usuario/chat_id/grupo), message, channel y "
            "sender_bot_token opcional."
        ),
        permissions=["network"],
        latency_hint="fast",
        requires_secrets=["telegram_bot_token"],
        dry_run_safe=True,
    )(_send_message_v2_impl)
except Exception:  # noqa: BLE001
    send_message_v2 = _send_message_v2_impl
