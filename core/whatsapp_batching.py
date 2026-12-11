"""Durable inbox batches. No network, response generation or sends here."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

from memory.conversation_manager import _atomic_json


def message_key(message: dict) -> str:
    chat_id = str(message.get("chatId") or "").strip()
    msg_id = str(message.get("id") or "").strip()
    # Without stable identity we can display/archive, but cannot safely automate.
    return json.dumps([chat_id, msg_id], ensure_ascii=False) if chat_id and msg_id else ""


def message_time(message: dict) -> float | None:
    try:
        value = float(message.get("sendTime") or message.get("timestamp") or 0)
        if value > 1e12:
            value /= 1000
        return value if value > 0 else None
    except (ValueError, TypeError):
        return None


class WhatsAppInboxBuffer:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.RLock()

    @staticmethod
    def _persist(state_path: Path, state: dict) -> None:
        """Guardar el estado de lotes con respaldo para entornos sandbox.

        ``_atomic_json`` usa mkstemp (O_EXCL) que Windows en modo workspace-write
        rechaza dentro de directorios recién creados; si eso pasa por permisos,
        una escritura directa mantiene la información igual de durable.
        """
        try:
            _atomic_json(state_path, state)
        except PermissionError:
            tmp = state_path.with_suffix(".tmp")
            try:
                tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, state_path)
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass

    def _load(self):
        if not self.path.exists():
            return {"version": 1, "pending": {}, "seen": {}}
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("pending"), dict) or not isinstance(data.get("seen"), dict):
            raise ValueError("Estado de lotes WhatsApp inválido; no se enviará nada automáticamente")
        return data

    def ingest(self, messages, *, now=None, gap_seconds=15):
        now = time.time() if now is None else now
        with self.lock:
            state = self._load()
            existing = set(state["seen"])
            for batches in state["pending"].values():
                for batch in batches:
                    existing.update(message_key(m) for m in batch["messages"])
            added = []
            # The service returns chronological messages; explicit timestamps
            # also handle an inbox snapshot arriving in reverse order.
            for message in sorted(messages, key=lambda m: message_time(m) or now):
                key = message_key(message)
                if not key or key in existing or message.get("fromMe"):
                    continue
                existing.add(key)
                chat_id = str(message["chatId"]).strip()
                batches = state["pending"].setdefault(chat_id, [])
                stamp = message_time(message)
                last = batches[-1] if batches else None
                previous_stamp = message_time(last["messages"][-1]) if last else None
                same_burst = (last and last["status"] == "pending"
                              and not last.get("draft_text")
                              and len(last["messages"]) < 60
                              and (abs(stamp - previous_stamp) <= gap_seconds
                                   if stamp is not None and previous_stamp is not None
                                   else now - last["last_received_at"] <= gap_seconds))
                if not same_burst:
                    last = {"id": uuid.uuid4().hex, "status": "pending", "messages": [],
                            "created_at": now, "last_received_at": now}
                    batches.append(last)
                last["messages"].append(dict(message))
                last["last_received_at"] = now
                added.append(message)
            if added:
                self._persist(self.path, state)
            return added

    def ready(self, *, now=None, quiet_seconds=8, max_wait_seconds=45):
        now = time.time() if now is None else now
        with self.lock:
            state = self._load()
            ready = []
            for chat_id, batches in state["pending"].items():
                # Attempted batches have an uncertain external outcome and are
                # retained for review. They are never automatically replayed.
                batch = next((b for b in batches if b["status"] == "pending"), None)
                if batch and (now - batch["last_received_at"] >= quiet_seconds
                              or now - batch["created_at"] >= max_wait_seconds):
                    ready.append({**batch, "chat_id": chat_id})
            return sorted(ready, key=lambda b: b["created_at"])

    def mark_attempted(self, batch):
        with self.lock:
            state = self._load()
            current = next(b for b in state["pending"][batch["chat_id"]] if b["id"] == batch["id"])
            current["status"] = "attempted"
            self._persist(self.path, state)

    def save_enrichment(self, batch):
        """Checkpoint interpreted media without completing or sending the batch."""
        with self.lock:
            state = self._load()
            current = next(b for b in state["pending"][batch["chat_id"]] if b["id"] == batch["id"])
            updates = {message_key(m): m for m in batch["messages"]}
            for message in current["messages"]:
                updated = updates.get(message_key(message), {})
                for flag in ("voice_transcribed", "visual_understood"):
                    if updated.get(flag):
                        message[flag] = True
                        message["content"] = updated["content"]
            self._persist(self.path, state)

    def save_draft(self, batch, text):
        """Do not regenerate a completed draft when resource admission changes."""
        with self.lock:
            state = self._load()
            current = next(b for b in state["pending"][batch["chat_id"]] if b["id"] == batch["id"])
            current["draft_text"] = text
            self._persist(self.path, state)

    def complete(self, batch, *, now=None):
        now = time.time() if now is None else now
        with self.lock:
            state = self._load()
            batches = state["pending"].get(batch["chat_id"], [])
            current = next((b for b in batches if b["id"] == batch["id"]), None)
            if current is None:
                return
            for message in current["messages"]:
                state["seen"][message_key(message)] = now
            batches.remove(current)
            if not batches:
                state["pending"].pop(batch["chat_id"], None)
            # Longer than the service's bounded history; no per-poll reset.
            state["seen"] = dict(sorted(state["seen"].items(), key=lambda item: item[1])[-10000:])
            self._persist(self.path, state)
