"""Local Telegram history API. No bot startup, network calls or global memory."""
from __future__ import annotations

import threading
from memory import conversation_manager as conversations

# Reset and final send/check share this lock. Model generation never holds it.
DELIVERY_LOCK = threading.RLock()


def manager_from_id(conv_id: str) -> conversations.ConversationManager:
    if not str(conv_id).startswith("scoped_"):
        raise ValueError("Seleccione una conversación nueva de Telegram, no el archivo antiguo.")
    data = conversations.load_conversation(conv_id)
    scope = (data or {}).get("scope", {})
    if scope.get("channel") != "telegram":
        raise ValueError("La conversación no pertenece a Telegram.")
    manager = conversations.ConversationManager(**scope, title=data.get("title", "Telegram"))
    if manager.id != conv_id:
        raise ValueError("Identidad de conversación inválida.")
    manager.context(0)  # Validate disk scope before exposing the record.
    return manager


def list_history() -> list[dict]:
    rows = []
    folder = conversations.CONVERSATIONS_DIR / "channels"
    for path in folder.glob("scoped_*.json"):
        data = conversations.load_conversation(path.stem)
        if not isinstance(data, dict) or data.get("channel") != "telegram":
            continue
        manager = manager_from_id(path.stem)
        scope = manager.scope
        rows.append({"id": manager.id, "title": data.get("title", "Telegram"),
                     "scope": scope, "legacy": False, "updated_at": data["updated_at"],
                     "message_count": len(data.get("messages", []))})
    legacy = conversations.load_conversation("chat_telegram")
    if isinstance(legacy, dict):
        rows.append({"id": "chat_telegram", "title": "Archivo anterior (chats sin identificar)",
                     "scope": None, "legacy": True, "updated_at": legacy.get("updated_at", ""),
                     "message_count": len(legacy.get("messages", []))})
    rows.sort(key=lambda row: (row["legacy"], -_timestamp(row["updated_at"])))
    return rows


def _timestamp(value: str) -> float:
    from datetime import datetime
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError):
        return 0


def load_history(conv_id: str, limit: int = 200) -> dict:
    if conv_id != "chat_telegram":
        manager_from_id(conv_id)
    data = conversations.load_conversation(conv_id)
    if not isinstance(data, dict):
        raise ValueError("Historial no encontrado o ilegible.")
    # Bounded view; never return arbitrary metadata or task/private namespaces.
    messages = data.get("messages", [])
    start = max(0, len(messages) - max(1, min(int(limit), 500)))
    context_start = int(data.get("context_start", 0))
    return {"id": conv_id, "title": data.get("title", "Telegram"),
            "legacy": conv_id == "chat_telegram", "total": len(messages),
            "context_reset_at": data.get("context_reset_at"),
            "messages": [{"role": m.get("role"), "content": m.get("content", ""),
                          "participant_id": m.get("participant_id", ""),
                          "participant_name": m.get("participant_name", ""),
                          "timestamp": m.get("timestamp", ""),
                          "in_context": conv_id != "chat_telegram" and index >= context_start}
                         for index, m in enumerate(messages[start:], start)]}


def reset_history(conv_id: str) -> None:
    if not DELIVERY_LOCK.acquire(blocking=False):
        raise RuntimeError("Hay un envío en curso. Espere a que termine y vuelva a intentar.")
    try:
        manager_from_id(conv_id).reset_context()
    finally:
        DELIVERY_LOCK.release()
