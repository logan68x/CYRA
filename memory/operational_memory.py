"""Local operational namespace; never export job payloads to prompts or the Vault.

Conversation/Firebase persistence remains independent and unchanged. SQLite
transactions commit a task and its transition together, including checkpoints.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path


class OperationalMemory:
    def __init__(self, path: str | Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript("""
            CREATE TABLE IF NOT EXISTS operational_tasks (
                id TEXT PRIMARY KEY, payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS operational_transitions (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL, state TEXT NOT NULL, occurred_at TEXT NOT NULL
            );
        """)

    def save(self, task: dict) -> None:
        payload = json.dumps(task, ensure_ascii=False, allow_nan=False)
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO operational_tasks(id,payload) VALUES(?,?) "
                "ON CONFLICT(id) DO UPDATE SET payload=excluded.payload",
                (task["id"], payload),
            )
            self._db.execute(
                "INSERT INTO operational_transitions(task_id,state,occurred_at) VALUES(?,?,?)",
                (task["id"], task["state"], task["updated_at"]),
            )

    def count(self) -> int:
        with self._lock:
            row = self._db.execute("SELECT COUNT(*) FROM operational_tasks").fetchone()
            return int(row[0]) if row else 0

    def load(self, limit: int | None = None, offset: int = 0) -> list[dict]:
        with self._lock:
            # Corruption must be visible, not mistaken for an empty queue.
            if limit is not None:
                rows = self._db.execute(
                    "SELECT payload FROM operational_tasks ORDER BY rowid LIMIT ? OFFSET ?",
                    (max(0, int(limit)), max(0, int(offset))),
                )
            else:
                rows = self._db.execute(
                    "SELECT payload FROM operational_tasks ORDER BY rowid"
                )
            return [json.loads(row[0]) for row in rows]

    def close(self) -> None:
        with self._lock:
            self._db.close()
