# -*- coding: utf-8 -*-
"""memory/deep_memory.py — Fase 1: Memoria Profunda Unificada (patrones Mem0 + Graphiti + Letta).

Proporciona a CYRA una memoria persistente, temporal y consultable sobre SQLite + FTS5
para conocer mejor a cada usuario, entender su estilo y aconsejarlo con continuidad,
manteniendo aislamiento estricto de datos sensibles (`local_only`).

Arquitectura en 3 capas (100% local por defecto; hooks opcionales a mem0/graphiti):
  1. Letta Core Blocks: bloques estructurados y acotados por usuario (perfil, metas, estilo).
  2. Mem0 Fact Store: hechos reconciliados sin duplicados ni truncado FIFO ciego.
  3. Graphiti Temporal Graph: entidades y relaciones con validez temporal (valid_from / valid_until).
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from memory.memory_manager import (
    BASE_DIR,
    _canonical_category,
    _is_sensitive_entry,
)

_LOG = logging.getLogger("cyra.deep_memory")

DEEP_MEMORY_DB = BASE_DIR / "memory" / "deep_memory.sqlite3"
PRIVATE_DEEP_MEMORY_DB = BASE_DIR / "memory" / "deep_memory_private.local.sqlite3"

MAX_BLOCK_CHARS = 1500
_INSTANCE_LOCK = threading.RLock()
_DEFAULT_INSTANCE: Optional["DeepMemoryStore"] = None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm_token(text: str) -> str:
    t = unicodedata.normalize("NFD", str(text or ""))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9_]+", "_", t.lower()).strip("_")


def _clean_fts_query(text: str) -> str:
    tokens = [
        tok for tok in re.findall(r"[a-zA-Z0-9áéíóúüñÁÉÍÓÚÜÑ_]{3,}", str(text or ""))
    ]
    if not tokens:
        return ""
    seen = []
    for tok in tokens[:8]:
        low = tok.lower()
        if low not in seen:
            seen.append(low)
    return " OR ".join(f'"{t}"' for t in seen)


def _schema_sql() -> str:
    return """
    CREATE TABLE IF NOT EXISTS core_blocks (
        user_id TEXT NOT NULL,
        block_name TEXT NOT NULL,
        content TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (user_id, block_name)
    );
    CREATE TABLE IF NOT EXISTS facts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        category TEXT NOT NULL,
        fact_key TEXT NOT NULL,
        value TEXT NOT NULL,
        source TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 0.9,
        valid_from TEXT NOT NULL,
        valid_until TEXT,
        supersedes_id INTEGER
    );
    CREATE INDEX IF NOT EXISTS idx_facts_active
        ON facts(user_id, category, fact_key, valid_until);
    CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
        user_id UNINDEXED,
        category,
        fact_key,
        value,
        content='facts',
        content_rowid='id'
    );
    CREATE TRIGGER IF NOT EXISTS facts_ai AFTER INSERT ON facts BEGIN
        INSERT INTO facts_fts(rowid, user_id, category, fact_key, value)
        VALUES (new.id, new.user_id, new.category, new.fact_key, new.value);
    END;
    CREATE TRIGGER IF NOT EXISTS facts_ad AFTER DELETE ON facts BEGIN
        INSERT INTO facts_fts(facts_fts, rowid, user_id, category, fact_key, value)
        VALUES('delete', old.id, old.user_id, old.category, old.fact_key, old.value);
    END;
    CREATE TRIGGER IF NOT EXISTS facts_au AFTER UPDATE ON facts BEGIN
        INSERT INTO facts_fts(facts_fts, rowid, user_id, category, fact_key, value)
        VALUES('delete', old.id, old.user_id, old.category, old.fact_key, old.value);
        INSERT INTO facts_fts(rowid, user_id, category, fact_key, value)
        VALUES (new.id, new.user_id, new.category, new.fact_key, new.value);
    END;
    CREATE TABLE IF NOT EXISTS graph_entities (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        name TEXT NOT NULL,
        norm_name TEXT NOT NULL,
        entity_type TEXT NOT NULL,
        summary TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL,
        UNIQUE(user_id, norm_name)
    );
    CREATE TABLE IF NOT EXISTS graph_edges (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT NOT NULL,
        subject TEXT NOT NULL,
        predicate TEXT NOT NULL,
        object TEXT NOT NULL,
        confidence REAL NOT NULL DEFAULT 0.9,
        valid_from TEXT NOT NULL,
        valid_until TEXT,
        source TEXT NOT NULL DEFAULT 'system'
    );
    CREATE INDEX IF NOT EXISTS idx_edges_active
        ON graph_edges(user_id, subject, predicate, valid_until);
    """


class DeepMemoryStore:
    """Motor unificado Mem0 + Graphiti + Letta con particion estricta standard/private."""

    def __init__(
        self,
        db_path: str | Path = DEEP_MEMORY_DB,
        private_db_path: str | Path = PRIVATE_DEEP_MEMORY_DB,
    ) -> None:
        self.db_path = Path(db_path)
        self.private_db_path = Path(private_db_path)
        self._lock = threading.RLock()
        self._std_conn = self._open_conn(self.db_path)
        self._priv_conn = self._open_conn(self.private_db_path)

    @staticmethod
    def _open_conn(path: Path) -> sqlite3.Connection:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), check_same_thread=False, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.executescript(_schema_sql())
        return conn

    def _conn_for(self, sensitive: bool) -> sqlite3.Connection:
        return self._priv_conn if sensitive else self._std_conn

    def close(self) -> None:
        with self._lock:
            for conn in (self._std_conn, self._priv_conn):
                try:
                    conn.close()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Capa 1: Letta Core Memory Blocks
    # ------------------------------------------------------------------
    def set_core_block(
        self,
        user_id: str,
        block_name: str,
        content: str,
        *,
        sensitive: bool = False,
    ) -> None:
        uid = (user_id or "default").strip() or "default"
        bname = (block_name or "notes").strip()[:64]
        clean = str(content or "").strip()[:MAX_BLOCK_CHARS]
        conn = self._conn_for(sensitive)
        with self._lock, conn:
            conn.execute(
                """
                INSERT INTO core_blocks(user_id, block_name, content, updated_at)
                VALUES(?, ?, ?, ?)
                ON CONFLICT(user_id, block_name)
                DO UPDATE SET content=excluded.content, updated_at=excluded.updated_at
                """,
                (uid, bname, clean, _utc_now()),
            )

    def get_core_blocks(
        self,
        user_id: str = "default",
        *,
        include_sensitive: bool = False,
    ) -> dict[str, str]:
        uid = (user_id or "default").strip() or "default"
        blocks: dict[str, str] = {}
        with self._lock:
            for row in self._std_conn.execute(
                "SELECT block_name, content FROM core_blocks WHERE user_id=? ORDER BY block_name",
                (uid,),
            ):
                if row["content"]:
                    blocks[str(row["block_name"])] = str(row["content"])
            if include_sensitive:
                for row in self._priv_conn.execute(
                    "SELECT block_name, content FROM core_blocks WHERE user_id=? ORDER BY block_name",
                    (uid,),
                ):
                    if row["content"]:
                        blocks[f"priv_{row['block_name']}"] = str(row["content"])
        return blocks

    # ------------------------------------------------------------------
    # Capa 2: Mem0 Reconciliacion de Hechos + Validez Temporal
    # ------------------------------------------------------------------
    def add_or_reconcile_fact(
        self,
        category: str,
        fact_key: str,
        value: str,
        *,
        user_id: str = "default",
        source: str = "conversation",
        confidence: float = 0.9,
        sensitive: Optional[bool] = None,
    ) -> dict[str, Any]:
        uid = (user_id or "default").strip() or "default"
        cat = _canonical_category(category) or "notes"
        fkey = str(fact_key or "").strip()[:160]
        val = str(value or "").strip()[:1200]
        if not fkey or not val:
            return {"status": "skipped", "reason": "empty"}

        is_priv = (
            bool(sensitive)
            if sensitive is not None
            else _is_sensitive_entry(cat, fkey, val)
        )
        conn = self._conn_for(is_priv)
        now = _utc_now()

        with self._lock, conn:
            active = conn.execute(
                """
                SELECT id, value FROM facts
                WHERE user_id=? AND category=? AND fact_key=? AND valid_until IS NULL
                ORDER BY id DESC LIMIT 1
                """,
                (uid, cat, fkey),
            ).fetchone()

            if active and str(active["value"]).strip() == val:
                return {
                    "status": "unchanged",
                    "id": int(active["id"]),
                    "private": is_priv,
                }

            supersedes_id: Optional[int] = None
            if active:
                supersedes_id = int(active["id"])
                conn.execute(
                    "UPDATE facts SET valid_until=? WHERE id=?",
                    (now, supersedes_id),
                )

            cur = conn.execute(
                """
                INSERT INTO facts(
                    user_id, category, fact_key, value, source,
                    confidence, valid_from, valid_until, supersedes_id
                )
                VALUES(?, ?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (uid, cat, fkey, val, source, float(confidence), now, supersedes_id),
            )
            fact_id = int(cur.lastrowid)

        return {
            "status": "updated" if supersedes_id else "added",
            "id": fact_id,
            "supersedes_id": supersedes_id,
            "private": is_priv,
        }

    def get_fact_history(
        self,
        fact_key: str,
        *,
        user_id: str = "default",
        include_sensitive: bool = False,
    ) -> list[dict[str, Any]]:
        uid = (user_id or "default").strip() or "default"
        out: list[dict[str, Any]] = []
        conns = [self._std_conn, self._priv_conn] if include_sensitive else [self._std_conn]
        with self._lock:
            for idx, conn in enumerate(conns):
                for row in conn.execute(
                    """
                    SELECT id, category, fact_key, value, source, confidence,
                           valid_from, valid_until, supersedes_id
                    FROM facts
                    WHERE user_id=? AND fact_key=?
                    ORDER BY id ASC
                    """,
                    (uid, fact_key),
                ):
                    item = dict(row)
                    item["private"] = idx == 1
                    out.append(item)
        return out

    # ------------------------------------------------------------------
    # Capa 3: Graphiti Grafo Temporal de Entidades y Relaciones
    # ------------------------------------------------------------------
    def upsert_entity(
        self,
        name: str,
        entity_type: str = "concept",
        summary: str = "",
        *,
        user_id: str = "default",
        sensitive: Optional[bool] = None,
    ) -> None:
        uid = (user_id or "default").strip() or "default"
        clean_name = str(name or "").strip()[:160]
        if not clean_name:
            return
        is_priv = (
            bool(sensitive)
            if sensitive is not None
            else _is_sensitive_entry(entity_type, clean_name, summary)
        )
        conn = self._conn_for(is_priv)
        norm = _norm_token(clean_name) or clean_name.lower()
        with self._lock, conn:
            conn.execute(
                """
                INSERT INTO graph_entities(user_id, name, norm_name, entity_type, summary, updated_at)
                VALUES(?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, norm_name)
                DO UPDATE SET
                    entity_type=excluded.entity_type,
                    summary=CASE WHEN excluded.summary != '' THEN excluded.summary ELSE graph_entities.summary END,
                    updated_at=excluded.updated_at
                """,
                (uid, clean_name, norm, str(entity_type or "concept"), str(summary or "")[:600], _utc_now()),
            )

    def link_relation(
        self,
        subject: str,
        predicate: str,
        obj: str,
        *,
        user_id: str = "default",
        source: str = "conversation",
        confidence: float = 0.9,
        exclusive_predicate: bool = False,
        sensitive: Optional[bool] = None,
    ) -> dict[str, Any]:
        uid = (user_id or "default").strip() or "default"
        subj = str(subject or "").strip()[:160]
        pred = _norm_token(predicate) or str(predicate or "").strip()[:80]
        target = str(obj or "").strip()[:240]
        if not subj or not pred or not target:
            return {"status": "skipped"}

        is_priv = (
            bool(sensitive)
            if sensitive is not None
            else (_is_sensitive_entry(pred, subj, target) or _is_sensitive_entry(pred, target, subj))
        )
        conn = self._conn_for(is_priv)
        now = _utc_now()

        self.upsert_entity(subj, "entity", user_id=uid, sensitive=is_priv)
        self.upsert_entity(target, "entity", user_id=uid, sensitive=is_priv)

        with self._lock, conn:
            same = conn.execute(
                """
                SELECT id FROM graph_edges
                WHERE user_id=? AND subject=? AND predicate=? AND object=? AND valid_until IS NULL
                LIMIT 1
                """,
                (uid, subj, pred, target),
            ).fetchone()
            if same:
                return {"status": "unchanged", "id": int(same["id"]), "private": is_priv}

            if exclusive_predicate:
                conn.execute(
                    """
                    UPDATE graph_edges SET valid_until=?
                    WHERE user_id=? AND subject=? AND predicate=? AND valid_until IS NULL
                    """,
                    (now, uid, subj, pred),
                )

            cur = conn.execute(
                """
                INSERT INTO graph_edges(user_id, subject, predicate, object, confidence, valid_from, valid_until, source)
                VALUES(?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (uid, subj, pred, target, float(confidence), now, source),
            )
            return {"status": "added", "id": int(cur.lastrowid), "private": is_priv}

    # ------------------------------------------------------------------
    # Recuperacion Hibrida (FTS5 + Recientes + Vecinos de Grafo)
    # ------------------------------------------------------------------
    def query_context(
        self,
        query: str = "",
        *,
        user_id: str = "default",
        limit: int = 8,
        include_sensitive: bool = False,
    ) -> dict[str, Any]:
        uid = (user_id or "default").strip() or "default"
        lim = max(1, int(limit))
        fts_q = _clean_fts_query(query)
        facts_out: list[dict[str, Any]] = []
        edges_out: list[dict[str, Any]] = []
        seen_fact_ids: set[tuple[bool, int]] = set()

        conns = [(False, self._std_conn)]
        if include_sensitive:
            conns.append((True, self._priv_conn))

        with self._lock:
            for is_priv, conn in conns:
                if fts_q:
                    try:
                        rows = conn.execute(
                            """
                            SELECT f.id, f.category, f.fact_key, f.value, f.source, f.valid_from
                            FROM facts_fts
                            JOIN facts f ON f.id = facts_fts.rowid
                            WHERE facts_fts MATCH ? AND f.user_id=? AND f.valid_until IS NULL
                            ORDER BY bm25(facts_fts), f.id DESC
                            LIMIT ?
                            """,
                            (fts_q, uid, lim),
                        ).fetchall()
                        for r in rows:
                            key = (is_priv, int(r["id"]))
                            if key not in seen_fact_ids:
                                seen_fact_ids.add(key)
                                d = dict(r)
                                d["private"] = is_priv
                                facts_out.append(d)
                    except sqlite3.OperationalError:
                        pass

                # Completar con hechos vigentes recientes/clave
                recent_rows = conn.execute(
                    """
                    SELECT id, category, fact_key, value, source, valid_from
                    FROM facts
                    WHERE user_id=? AND valid_until IS NULL
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (uid, lim),
                ).fetchall()
                for r in recent_rows:
                    if len(facts_out) >= lim:
                        break
                    key = (is_priv, int(r["id"]))
                    if key not in seen_fact_ids:
                        seen_fact_ids.add(key)
                        d = dict(r)
                        d["private"] = is_priv
                        facts_out.append(d)

                # Aristas temporales activas relacionadas con la consulta o el usuario
                edge_rows = conn.execute(
                    """
                    SELECT subject, predicate, object, valid_from
                    FROM graph_edges
                    WHERE user_id=? AND valid_until IS NULL
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (uid, lim),
                ).fetchall()
                for r in edge_rows:
                    d = dict(r)
                    d["private"] = is_priv
                    edges_out.append(d)

        return {
            "user_id": uid,
            "core_blocks": self.get_core_blocks(uid, include_sensitive=include_sensitive),
            "facts": facts_out[:lim],
            "relations": edges_out[:lim],
        }

    def format_for_prompt(
        self,
        query: str = "",
        *,
        user_id: str = "default",
        limit: int = 8,
        include_sensitive: bool = False,
    ) -> str:
        ctx = self.query_context(
            query,
            user_id=user_id,
            limit=limit,
            include_sensitive=include_sensitive,
        )
        blocks = ctx["core_blocks"]
        facts = ctx["facts"]
        rels = ctx["relations"]
        if not blocks and not facts and not rels:
            return ""

        lines = ["[DEEP MEMORY & USER UNDERSTANDING]"]
        if blocks:
            lines.append("Core user blocks (estilo, metas y contexto estable):")
            for bname, content in blocks.items():
                lines.append(f"  - {bname}: {content}")
        if facts:
            lines.append("Reconciled active facts:")
            for f in facts:
                lines.append(f"  - [{f['category']}] {f['fact_key']}: {f['value']}")
        if rels:
            lines.append("Temporal graph relations:")
            for r in rels:
                lines.append(f"  - {r['subject']} --{r['predicate']}--> {r['object']}")
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------------------
    # Extraccion Continua de Conocimiento del Usuario (Estilo, Metas, Idioma)
    # ------------------------------------------------------------------
    def observe_user_utterance(
        self,
        text: str,
        *,
        user_id: str = "default",
        source: str = "conversation",
    ) -> list[dict[str, Any]]:
        """Extrae senales claras de preferencias, metas o idioma sin llamadas LLM extra."""
        raw = str(text or "").strip()
        if len(raw) < 6:
            return []
        low = raw.lower()
        observed: list[dict[str, Any]] = []

        # 1) Idioma y estilo de respuesta
        if re.search(r"\b(hablame|háblame|respóndeme|respondeme|escríbeme|escribeme)\s+en\s+(español|espanol|inglés|ingles|english)\b", low):
            lang = "Inglés" if ("inglés" in low or "ingles" in low or "english" in low) else "Español"
            observed.append(self.add_or_reconcile_fact("preferences", "language_preference", lang, user_id=user_id, source=source))
            self.link_relation(user_id, "prefers_language", lang, user_id=user_id, source=source, exclusive_predicate=True)

        if re.search(r"\b(tuteame|tutéame|háblame de vos|voseo|trato formal|de usted)\b", low):
            style = "formal (usted)" if ("formal" in low or "usted" in low) else ("voseo" if ("vos" in low or "voseo" in low) else "tuteo")
            observed.append(self.add_or_reconcile_fact("preferences", "addressing_style", style, user_id=user_id, source=source))

        # 2) Objetivos o proyectos activos
        m_goal = re.search(
            r"\b(?:mi objetivo es|quiero aprender|estoy estudiando|estoy aprendiendo|estoy trabajando en)\s+([^.!?\n]{4,90})",
            raw,
            re.IGNORECASE,
        )
        if m_goal:
            goal_val = m_goal.group(1).strip(" .,:;")
            is_study = any(tok in low for tok in ("aprender", "estudiando"))
            cat = "wishes" if is_study else "projects"
            pred = "studying" if is_study else "working_on"
            key = f"active_{pred}_{_norm_token(goal_val)[:36]}"
            observed.append(self.add_or_reconcile_fact(cat, key, goal_val, user_id=user_id, source=source))
            self.link_relation(user_id, pred, goal_val, user_id=user_id, source=source)

        # 3) Pistas de entorno (base para Fase 2 ContextModeRouter)
        env_hint = None
        if any(tok in low for tok in ("clase", "examen", "repasar", "flashcard", "estudiar", "tutor")):
            env_hint = "educativo"
        elif any(tok in low for tok in ("reunión", "reunion", "cliente", "factura", "pull request", "sprint", "deploy", "empresa")):
            env_hint = "laboral"
        if env_hint:
            self.set_core_block(user_id, "last_environment", f"Último entorno detectado: {env_hint}")

        return observed

    # ------------------------------------------------------------------
    # Migracion Idempotente desde Fuentes Legacy (long_term/profile/goals)
    # ------------------------------------------------------------------
    def sync_from_legacy_stores(self, base_dir: Path | None = None, user_id: str = "default") -> dict[str, int]:
        root = Path(base_dir) if base_dir else BASE_DIR
        counts = {"facts_migrated": 0, "private_migrated": 0, "goals_migrated": 0, "habits_migrated": 0}

        def _ingest_mem_file(path: Path, force_sensitive: bool) -> None:
            if not path.exists():
                return
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return
            if not isinstance(data, dict):
                return
            for cat, bucket in data.items():
                if not isinstance(bucket, dict):
                    continue
                for k, v in bucket.items():
                    val = v.get("value") if isinstance(v, dict) and "value" in v else v
                    res = self.add_or_reconcile_fact(
                        str(cat),
                        str(k),
                        str(val),
                        user_id=user_id,
                        source=f"legacy:{path.name}",
                        sensitive=True if force_sensitive else None,
                    )
                    if res.get("status") in {"added", "updated"}:
                        if res.get("private"):
                            counts["private_migrated"] += 1
                        else:
                            counts["facts_migrated"] += 1

        _ingest_mem_file(root / "memory" / "long_term.json", force_sensitive=False)
        _ingest_mem_file(root / "memory" / "long_term_private.local.json", force_sensitive=True)

        goals_path = root / "config" / "goals.json"
        if goals_path.exists():
            try:
                goals = json.loads(goals_path.read_text(encoding="utf-8"))
                if isinstance(goals, list):
                    for idx, g in enumerate(goals):
                        if str(g).strip():
                            res = self.add_or_reconcile_fact(
                                "wishes",
                                f"goal_{idx+1}",
                                str(g).strip(),
                                user_id=user_id,
                                source="legacy:goals.json",
                            )
                            self.link_relation(user_id, "has_goal", str(g).strip(), user_id=user_id, source="legacy:goals.json")
                            if res.get("status") in {"added", "updated"}:
                                counts["goals_migrated"] += 1
            except Exception:
                pass

        profile_path = root / "config" / "user_profile.json"
        if profile_path.exists():
            try:
                prof = json.loads(profile_path.read_text(encoding="utf-8"))
                if isinstance(prof, dict):
                    name = str(prof.get("name") or "").strip()
                    if name and name.lower() not in {"sir", "usuario"}:
                        res = self.add_or_reconcile_fact("identity", "preferred_name", name, user_id=user_id, source="legacy:user_profile.json")
                        if res.get("status") in {"added", "updated"}:
                            counts["facts_migrated"] += 1
                    habits = prof.get("habits")
                    if isinstance(habits, dict):
                        top_habits = sorted(habits.items(), key=lambda kv: -int(kv[1] or 0))[:10]
                        if top_habits:
                            summary = ", ".join(f"{k} ({v}x)" for k, v in top_habits)
                            self.set_core_block(user_id, "tool_habits", summary)
                            counts["habits_migrated"] = len(top_habits)
            except Exception:
                pass

        return counts


def get_deep_memory() -> DeepMemoryStore:
    global _DEFAULT_INSTANCE
    with _INSTANCE_LOCK:
        if _DEFAULT_INSTANCE is None:
            _DEFAULT_INSTANCE = DeepMemoryStore()
        return _DEFAULT_INSTANCE
