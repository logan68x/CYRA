# -*- coding: utf-8 -*-
"""Handler del módulo de secretaria de WhatsApp (carga perezosa).

Sprint 4 — Adopción de `@cyra_tool` (Camino 1).

WhatsApp Secretary es la herramienta más compleja de CYRA (~105 KB en
`actions/whatsapp_secretary.py`). Soporta 25+ acciones. La v2 acá adopta
`@cyra_tool` con un set amplio de kwargs nominales para que el LLM pueda
invocar la acción correcta sin tener que memorizar el contrato histórico
de `parameters: dict`.
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTA.
# ---------------------------------------------------------------------------
def whatsapp_secretary(parameters: dict, player=None, speak=None) -> str:
    from actions.whatsapp_secretary import whatsapp_secretary as _impl
    return _impl(parameters, player=player, speak=speak)


# ---------------------------------------------------------------------------
# v2 — adoptada con @cyra_tool.
# ---------------------------------------------------------------------------
# Mapeo de kwargs a parameters dict histórico. Mantiene retrocompatibilidad.
def _build_params(action: str = "status",
                  enable: bool = None,
                  day: str = "",
                  days: int = 0,
                  groups: str = "",
                  group: str = "",
                  receiver: str = "",
                  message: str = "",
                  text: str = "",
                  message_text: str = "",
                  match: str = "",
                  response: str = "",
                  time: str = "",
                  days_of_week: str = "",
                  index: int = None,
                  limit: int = 0,
                  query: str = "",
                  confirm: bool = None,
                  reference: str = "") -> dict:
    params: dict = {"action": action}
    if enable is not None:
        params["enable"] = enable
    if day:
        params["day"] = day
    if days:
        params["days"] = days
    if groups:
        params["groups"] = groups
    if group:
        params["group"] = group
    if receiver:
        params["receiver"] = receiver
    if message:
        params["message"] = message
    if text:
        params["text"] = text
    if message_text:
        params["message_text"] = message_text
    if match:
        params["match"] = match
    if response:
        params["response"] = response
    if time:
        params["time"] = time
    if days_of_week:
        params["days_of_week"] = days_of_week
    if index is not None:
        params["index"] = index
    if limit:
        params["limit"] = limit
    if query:
        params["query"] = query
    if confirm is not None:
        params["confirm"] = confirm
    if reference:
        params["reference"] = reference
    return params


def _whatsapp_secretary_v2_impl(
    action: str = "status",
    enable: bool = None,
    day: str = "",
    days: int = 0,
    groups: str = "",
    group: str = "",
    receiver: str = "",
    message: str = "",
    text: str = "",
    message_text: str = "",
    match: str = "",
    response: str = "",
    time: str = "",
    days_of_week: str = "",
    index: int = None,
    limit: int = 0,
    query: str = "",
    confirm: bool = None,
    reference: str = "",
    speak: str = "",
) -> dict:
    """WhatsApp Secretary — secretaria de WhatsApp de CYRA.

    Acciones soportadas: status, start, set_auto, list_groups, list_contacts,
    write, authorize_groups, check, read_group, summarize_group, get_summary,
    forget_group, response_log, list_days, memory_day, generate_reply,
    cancel_reply, reply, authorize_contact, revoke, list_canned, add_canned,
    remove_canned, list_schedule, schedule_message, remove_schedule, config.

    Args:
        action: acción a ejecutar (ver actions/whatsapp_secretary.py).
        enable: para set_auto (true/false).
        day: día en formato YYYY-MM-DD para memory_day.
        days: cantidad de días para response_log/list_days.
        groups: lista separada por comas para authorize_groups.
        group: nombre de grupo individual.
        receiver: destinatario (número/nombre/chatId).
        message/text/message_text: cuerpo del mensaje.
        match: palabra clave para add_canned.
        response: texto de respuesta programada.
        time: horario HH:MM para schedule_message.
        days_of_week: días (0=domingo..6=sábado) para schedule_message.
        index: índice para remove_schedule/remove_canned.
        limit: cantidad máxima de mensajes a leer en check.
        query: pregunta para memory_day u otras acciones.
        confirm: true para confirmar envío de generate_reply.
        reference: referencia libre.
        speak: hablar la respuesta con TTS (true/false/"auto").
    """
    params = _build_params(
        action=action, enable=enable, day=day, days=days, groups=groups,
        group=group, receiver=receiver, message=message, text=text,
        message_text=message_text, match=match, response=response,
        time=time, days_of_week=days_of_week, index=index, limit=limit,
        query=query, confirm=confirm, reference=reference,
    )
    from actions.whatsapp_secretary import whatsapp_secretary as _legacy
    # El wrapper acepta speak como kwarg.
    try:
        if speak:
            out = _legacy(params, player=None, speak=speak)
        else:
            out = _legacy(params, player=None)
    except TypeError:
        # Back-compat con wrappers que no acepten speak kwarg.
        out = _legacy(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


try:
    from core.tool_decorators import cyra_tool
    whatsapp_secretary_v2 = cyra_tool(
        name="whatsapp_secretary_v2",
        description=(
            "Secretaria de WhatsApp: lee y responde mensajes respetando la "
            "política de autorización. Acciones: status, start, set_auto, "
            "list_groups, list_contacts, write, authorize_groups, check, "
            "read_group, summarize_group, get_summary, forget_group, "
            "response_log, list_days, memory_day, generate_reply, cancel_reply, "
            "reply, authorize_contact, revoke, list_canned, add_canned, "
            "remove_canned, list_schedule, schedule_message, remove_schedule, config."
        ),
        permissions=["network", "filesystem"],
        latency_hint="medium",
        dry_run_safe=False,   # 'reply' puede tener side-effects reales
    )(_whatsapp_secretary_v2_impl)
except Exception:  # noqa: BLE001
    whatsapp_secretary_v2 = _whatsapp_secretary_v2_impl
