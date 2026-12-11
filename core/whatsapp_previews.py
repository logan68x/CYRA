"""Contact cards from the chat catalog, not just a bounded incoming inbox."""

def build_previews(chats, messages, config, limit=5, authorize=None):
    if authorize is None:
        from actions.whatsapp_secretary import _chat_is_authorized
        authorize = _chat_is_authorized
    limit = max(1, min(int(limit or 5), 50))
    known = {str(c.get("id") or c.get("chatId") or ""): c for c in chats if c.get("id") or c.get("chatId")}
    cards = {}
    def card(key, incoming=None):
        metadata = known.get(key) or {}
        incoming = incoming or {}
        name = metadata.get("name") or incoming.get("chatName") or incoming.get("sender") or key
        is_group = bool(metadata.get("isGroup")) if metadata else bool(incoming.get("isGroup"))
        identity = {"id": key, "chatId": key, "name": name, "chatName": name,
                    "isGroup": is_group, "sender": key}
        return {"id": key, "name": name, "isGroup": is_group,
                "authorized": bool(authorize(identity, config)), "messages": []}
    # Every known authorized chat remains visible even with no incoming preview.
    for key in known:
        item = card(key)
        if item["authorized"]:
            cards[key] = item
    seen = {}
    for message in messages:
        key = str(message.get("chatId") or message.get("sender") or "")
        if not key:
            continue
        item = cards.setdefault(key, card(key, message))
        mid = message.get("id")
        if mid and mid in seen.setdefault(key, set()):
            continue
        if mid:
            seen[key].add(mid)
        item["messages"].append(message)
    for item in cards.values():
        item["messages"] = item["messages"][-limit:]
    return sorted(cards.values(), key=lambda item: (not item["authorized"], not bool(item["messages"]), item["name"].casefold(), item["id"]))
