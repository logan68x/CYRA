# -*- coding: utf-8 -*-
"""core/context_modes.py — Fase 2: ContextModeRouter multi-entorno y tutor FSRS.

Adapta a CYRA de forma fluida (con histéresis para evitar saltos bruscos) entre
tres entornos humanos principales:
  1. educativo — Tutor socrático con repetición espaciada tipo FSRS y nivel adaptativo.
  2. charlas   — Conversación natural, empática, baja fricción y consejo cercano.
  3. laboral   — Productividad ejecutiva/técnica, cero sarcasmo externo y confirmación MCP.
"""
from __future__ import annotations

import logging
import math
import re
import sqlite3
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

_LOG = logging.getLogger("cyra.context_modes")

BASE_DIR = Path(__file__).resolve().parent.parent
STUDY_FSRS_DB = BASE_DIR / "memory" / "study_fsrs.sqlite3"

VALID_MODES: tuple[str, ...] = ("educativo", "charlas", "laboral")

try:
    import fsrs as _external_fsrs  # type: ignore
except Exception:
    _external_fsrs = None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFD", str(text or ""))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t.lower()).strip()


# ---------------------------------------------------------------------------
# Motor FSRS nativo (compatible con py-fsrs; zero-dependency fallback real)
# ---------------------------------------------------------------------------
class StudyFSRSStore:
    """Almacenamiento SQLite de tarjetas de estudio con planificador FSRS."""

    def __init__(self, db_path: str | Path = STUDY_FSRS_DB) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False, timeout=10)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS study_cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                topic TEXT NOT NULL,
                prompt TEXT NOT NULL,
                answer TEXT NOT NULL,
                level TEXT NOT NULL DEFAULT 'intermedio',
                stability REAL NOT NULL DEFAULT 1.0,
                difficulty REAL NOT NULL DEFAULT 5.0,
                reps INTEGER NOT NULL DEFAULT 0,
                lapses INTEGER NOT NULL DEFAULT 0,
                last_review TEXT,
                due_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_study_due
                ON study_cards(user_id, due_at);
            """
        )

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    @staticmethod
    def retrievability(stability_days: float, elapsed_days: float) -> float:
        s = max(0.1, float(stability_days))
        t = max(0.0, float(elapsed_days))
        return float((1.0 + t / (9.0 * s)) ** -1.0)

    def add_card(
        self,
        topic: str,
        prompt: str,
        answer: str,
        *,
        user_id: str = "default",
        level: str = "intermedio",
    ) -> dict[str, Any]:
        uid = (user_id or "default").strip() or "default"
        now_iso = _utc_now().isoformat(timespec="seconds")
        with self._lock, self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO study_cards(user_id, topic, prompt, answer, level, stability, difficulty, reps, lapses, due_at, created_at)
                VALUES(?, ?, ?, ?, ?, 1.0, 5.0, 0, 0, ?, ?)
                """,
                (uid, topic.strip()[:120], prompt.strip()[:800], answer.strip()[:1200], level.strip()[:32], now_iso, now_iso),
            )
            return {
                "id": int(cur.lastrowid),
                "user_id": uid,
                "topic": topic.strip(),
                "due_at": now_iso,
                "uses_external_fsrs": _external_fsrs is not None,
            }

    def review_card(self, card_id: int, rating: int = 3) -> dict[str, Any]:
        """Califica una tarjeta: 1=Again, 2=Hard, 3=Good, 4=Easy."""
        r = max(1, min(4, int(rating)))
        now = _utc_now()
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT * FROM study_cards WHERE id=?",
                (int(card_id),),
            ).fetchone()
            if not row:
                return {"ok": False, "error": f"Tarjeta {card_id} no encontrada."}

            stability = float(row["stability"])
            difficulty = float(row["difficulty"])
            reps = int(row["reps"])
            lapses = int(row["lapses"])

            elapsed_days = 0.0
            if row["last_review"]:
                try:
                    prev = datetime.fromisoformat(row["last_review"])
                    elapsed_days = max(0.0, (now - prev).total_seconds() / 86400.0)
                except Exception:
                    elapsed_days = 0.0

            ret = self.retrievability(stability, elapsed_days)

            # Ajuste FSRS calibrado (dificultad 1..10, estabilidad en días)
            diff_delta = {1: 0.9, 2: 0.35, 3: -0.15, 4: -0.45}[r]
            new_diff = max(1.0, min(10.0, difficulty + diff_delta))

            if r == 1:
                new_stab = max(0.2, stability * 0.45)
                lapses += 1
                interval_days = 0.25  # repaso en ~6h
            else:
                gain_mult = {2: 1.2, 3: 2.1, 4: 3.1}[r]
                difficulty_factor = max(0.45, (11.0 - new_diff) / 8.0)
                retention_bonus = 1.0 + (1.0 - ret) * 0.6
                if reps == 0:
                    new_stab = {2: 1.0, 3: 2.5, 4: 4.5}[r]
                else:
                    new_stab = min(3650.0, stability * gain_mult * difficulty_factor * retention_bonus)
                interval_days = max(1.0, round(new_stab, 2))
            reps += 1

            due_at = (now + timedelta(days=interval_days)).isoformat(timespec="seconds")
            last_rev = now.isoformat(timespec="seconds")
            self._conn.execute(
                """
                UPDATE study_cards
                SET stability=?, difficulty=?, reps=?, lapses=?, last_review=?, due_at=?
                WHERE id=?
                """,
                (new_stab, new_diff, reps, lapses, last_rev, due_at, int(card_id)),
            )
            return {
                "ok": True,
                "id": int(card_id),
                "rating": r,
                "stability_days": round(new_stab, 2),
                "difficulty": round(new_diff, 2),
                "retrievability": round(ret, 3),
                "next_interval_days": interval_days,
                "due_at": due_at,
                "reps": reps,
                "lapses": lapses,
            }

    def due_cards(
        self,
        user_id: str = "default",
        *,
        limit: int = 5,
        now: Optional[datetime] = None,
    ) -> list[dict[str, Any]]:
        uid = (user_id or "default").strip() or "default"
        ref = (now or _utc_now()).isoformat(timespec="seconds")
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, topic, prompt, answer, level, stability, difficulty, reps, due_at
                FROM study_cards
                WHERE user_id=? AND due_at <= ?
                ORDER BY due_at ASC, id ASC
                LIMIT ?
                """,
                (uid, ref, max(1, int(limit))),
            ).fetchall()
            return [dict(r) for r in rows]

    def stats(self, user_id: str = "default") -> dict[str, Any]:
        uid = (user_id or "default").strip() or "default"
        now_iso = _utc_now().isoformat(timespec="seconds")
        with self._lock:
            total = int(
                self._conn.execute("SELECT COUNT(*) FROM study_cards WHERE user_id=?", (uid,)).fetchone()[0]
            )
            due = int(
                self._conn.execute(
                    "SELECT COUNT(*) FROM study_cards WHERE user_id=? AND due_at <= ?",
                    (uid, now_iso),
                ).fetchone()[0]
            )
            return {"user_id": uid, "total_cards": total, "due_now": due}


# ---------------------------------------------------------------------------
# Clasificador y Router con Histeresis (Educativo / Charlas / Laboral)
# ---------------------------------------------------------------------------
@dataclass
class ModeSignal:
    mode: str
    confidence: float
    reason: str
    scores: dict[str, float] = field(default_factory=dict)


@dataclass
class _RouterState:
    current_mode: str = "charlas"
    manual_lock: Optional[str] = None
    pending_mode: Optional[str] = None
    pending_hits: int = 0
    last_reason: str = "inicio"


_LEXICAL_SIGNALS: dict[str, tuple[str, ...]] = {
    "educativo": (
        "estudiar", "estudiando", "aprender", "aprendiendo", "examen", "parcial",
        "clase", "tutor", "explicame", "explicacion", "no entiendo", "paso a paso",
        "ejercicio", "practica", "repasar", "repaso", "flashcard", "fsrs", "teorema",
        "como funciona", "ensename", "curso", "materia", "leccion", "quiz",
    ),
    "laboral": (
        "cliente", "clientes", "factura", "facturar", "arca", "afip", "reunion",
        "presupuesto", "contrato", "informe", "reporte", "deploy", "commit",
        "pull request", "github", "repositorio", "sprint", "ticket", "issue",
        "correo laboral", "gmail", "empresa", "proyecto", "servidor", "mcp",
        "codigo", "python", "bug", "auditoria", "produccion", "kpi", "venta",
    ),
    "charlas": (
        "como estas", "que tal", "charlemos", "conversar", "aburrido", "aburrida",
        "chiste", "pelicula", "serie", "musica", "spotify", "finde", "fin de semana",
        "consejo personal", "me siento", "animo", "cuentame algo", "contame",
        "amigo", "charla", "ocio", "descansar", "tomar algo",
    ),
}

_MODE_DIRECTIVES: dict[str, str] = {
    "educativo": (
        "## MODO DE ENTORNO ACTIVO: EDUCATIVO (TUTOR SOCRATICO + FSRS)\n"
        "- Actua como tutor paciente, claro y motivador: guia con preguntas breves para verificar comprension antes de dar toda la solucion servida.\n"
        "- Adapta la profundidad tecnica al nivel demostrado por el usuario (principiante / intermedio / avanzado).\n"
        "- Propone un ejercicio corto o repaso activo cuando cierre una explicacion; evita sarcasmo o ironia al enseñar."
    ),
    "charlas": (
        "## MODO DE ENTORNO ACTIVO: CHARLAS Y COMPANIA\n"
        "- Tono cercano, natural, empatico y con baja friccion conversacional.\n"
        "- Escucha motivaciones, estado de animo e intereses personales; aconseja con calidez y criterio practico.\n"
        "- El humor ligero solo aplica en contexto privado de confianza y nunca si el usuario expresa malestar."
    ),
    "laboral": (
        "## MODO DE ENTORNO ACTIVO: LABORAL (COPILOTO EJECUTIVO Y TECNICO)\n"
        "- Respuestas directas, estructuradas, verificables y orientadas a resultados sin relleno.\n"
        "- Cero sarcasmo o bromas en correos, documentos, informes o comunicacion hacia clientes y terceros.\n"
        "- Exige confirmacion humana explicita antes de mutar datos, ejecutar MCPs externos con efecto o enviar mensajes a terceros."
    ),
}


class ContextModeRouter:
    """Enrutador contextual con histeresis entre Educativo, Charlas y Laboral."""

    def __init__(self, study_store: Optional[StudyFSRSStore] = None) -> None:
        self._lock = threading.RLock()
        self._states: dict[str, _RouterState] = {}
        self.study_store = study_store or StudyFSRSStore()

    def _state(self, user_id: str = "default") -> _RouterState:
        uid = (user_id or "default").strip() or "default"
        with self._lock:
            st = self._states.get(uid)
            if st is None:
                st = _RouterState()
                self._states[uid] = st
            return st

    def get_mode(self, user_id: str = "default") -> str:
        return self._state(user_id).current_mode

    def get_status(self, user_id: str = "default") -> dict[str, Any]:
        st = self._state(user_id)
        return {
            "mode": st.current_mode,
            "manual_lock": st.manual_lock,
            "pending_mode": st.pending_mode,
            "pending_hits": st.pending_hits,
            "last_reason": st.last_reason,
            "study_stats": self.study_store.stats(user_id),
        }

    def set_manual_mode(self, mode: str, *, user_id: str = "default") -> dict[str, Any]:
        m = _norm(mode)
        st = self._state(user_id)
        with self._lock:
            if m in {"auto", "automatico", "reset"}:
                st.manual_lock = None
                st.pending_mode = None
                st.pending_hits = 0
                st.last_reason = "cambio automatico rehabilitado"
                return {"ok": True, "mode": st.current_mode, "manual_lock": None}
            if m not in VALID_MODES:
                return {"ok": False, "error": f"Modo invalido: {mode}. Usa educativo, charlas, laboral o auto."}
            st.manual_lock = m
            st.current_mode = m
            st.pending_mode = None
            st.pending_hits = 0
            st.last_reason = f"fijado manualmente a {m}"
            return {"ok": True, "mode": m, "manual_lock": m}

    def classify_turn(
        self,
        text: str,
        *,
        active_app: str = "",
        channel: str = "",
    ) -> ModeSignal:
        norm_txt = _norm(text)
        scores: dict[str, float] = {m: 0.0 for m in VALID_MODES}
        hits_detail: dict[str, list[str]] = {m: [] for m in VALID_MODES}

        for mode, keywords in _LEXICAL_SIGNALS.items():
            for kw in keywords:
                if kw in norm_txt:
                    scores[mode] += 0.35
                    hits_detail[mode].append(kw)

        app_low = _norm(active_app)
        if any(tok in app_low for tok in ("code", "vscode", "terminal", "powershell", "excel", "outlook", "slack")):
            scores["laboral"] += 0.25
        elif any(tok in app_low for tok in ("anki", "obsidian", "jupyter")):
            scores["educativo"] += 0.20

        chan_low = _norm(channel)
        if "whatsapp" in chan_low:
            scores["laboral"] += 0.15

        best_mode = max(VALID_MODES, key=lambda m: scores[m])
        best_score = min(1.0, scores[best_mode])
        second_score = sorted(scores.values(), reverse=True)[1]
        if best_score <= 0.0 or (best_score - second_score) < 0.05 and best_score < 0.35:
            return ModeSignal(mode=best_mode, confidence=0.0, reason="turno neutro", scores=scores)

        matched = ", ".join(hits_detail[best_mode][:3]) or active_app or channel or "contexto"
        return ModeSignal(
            mode=best_mode,
            confidence=round(best_score, 3),
            reason=f"senales: {matched}",
            scores=scores,
        )

    def observe_turn(
        self,
        text: str,
        *,
        user_id: str = "default",
        active_app: str = "",
        channel: str = "",
    ) -> dict[str, Any]:
        """Actualiza el modo aplicando histeresis para evitar oscilaciones bruscas."""
        st = self._state(user_id)
        sig = self.classify_turn(text, active_app=active_app, channel=channel)
        with self._lock:
            if st.manual_lock:
                return {"mode": st.current_mode, "changed": False, "locked": True, "signal": sig.confidence}
            if sig.confidence < 0.25 or sig.mode == st.current_mode:
                if sig.mode == st.current_mode:
                    st.pending_mode = None
                    st.pending_hits = 0
                return {"mode": st.current_mode, "changed": False, "locked": False, "signal": sig.confidence}

            # Cambio inmediato ante senal fuerte (>=0.65), sino tras 2 turnos coherentes
            if sig.confidence >= 0.65:
                st.current_mode = sig.mode
                st.pending_mode = None
                st.pending_hits = 0
                st.last_reason = sig.reason
                return {"mode": st.current_mode, "changed": True, "locked": False, "reason": sig.reason}

            if st.pending_mode == sig.mode:
                st.pending_hits += 1
            else:
                st.pending_mode = sig.mode
                st.pending_hits = 1

            if st.pending_hits >= 2:
                st.current_mode = sig.mode
                st.pending_mode = None
                st.pending_hits = 0
                st.last_reason = f"histeresis confirmada ({sig.reason})"
                return {"mode": st.current_mode, "changed": True, "locked": False, "reason": st.last_reason}

            return {
                "mode": st.current_mode,
                "changed": False,
                "pending_mode": st.pending_mode,
                "pending_hits": st.pending_hits,
                "locked": False,
            }

    def build_proactive_advice(self, user_id: str = "default") -> list[dict[str, str]]:
        """Genera recomendaciones accionables segun el modo y memoria del usuario."""
        advice: list[dict[str, str]] = []
        mode = self.get_mode(user_id)
        due = self.study_store.due_cards(user_id, limit=3)
        if due:
            topics = ", ".join(c["topic"] for c in due)
            advice.append({
                "type": "study_review",
                "mode": "educativo",
                "message": f"Tienes {len(due)} repaso(s) FSRS pendiente(s): {topics}.",
            })

        try:
            from memory.deep_memory import get_deep_memory
            ctx = get_deep_memory().query_context("", user_id=user_id, limit=5, include_sensitive=False)
            goals = [f["value"] for f in ctx["facts"] if f["category"] in {"wishes", "projects"}]
            if goals:
                advice.append({
                    "type": "goal_followup",
                    "mode": mode,
                    "message": f"Foco activo registrado para acompanarte: {goals[0]}.",
                })
        except Exception:
            pass
        return advice

    def build_mode_prompt(self, user_id: str = "default") -> str:
        st = self._state(user_id)
        directive = _MODE_DIRECTIVES.get(st.current_mode, _MODE_DIRECTIVES["charlas"])
        lines = [directive]
        if st.manual_lock:
            lines.append(f"- Fijacion activa por el usuario: modo '{st.manual_lock}' (/modo auto para volver a adaptacion automatica).")
        due = self.study_store.due_cards(user_id, limit=3)
        if st.current_mode == "educativo" and due:
            items = "; ".join(f"#{c['id']} {c['topic']} ({c['level']})" for c in due)
            lines.append(f"- Repasos FSRS vencidos para sugerir si conviene: {items}.")
        advice = self.build_proactive_advice(user_id)
        if advice:
            lines.append("- Senales de acompaniamento: " + " | ".join(a["message"] for a in advice[:2]))
        return "\n".join(lines)

    def handle_mode_command(self, text: str, *, user_id: str = "default") -> Optional[str]:
        """Procesa comandos locales `/modo <educativo|charlas|laboral|auto|estado>`."""
        raw = str(text or "").strip()
        if not raw.lower().startswith("/modo"):
            return None
        parts = raw.split(maxsplit=1)
        arg = _norm(parts[1]) if len(parts) > 1 else "estado"
        if arg in {"", "estado", "status"}:
            st = self.get_status(user_id)
            lock_txt = st["manual_lock"] or "automatico"
            return (
                f"Entorno activo: {st['mode']} (control: {lock_txt}). "
                f"Tarjetas de estudio: {st['study_stats']['total_cards']} totales, "
                f"{st['study_stats']['due_now']} pendientes de repaso."
            )
        res = self.set_manual_mode(arg, user_id=user_id)
        if not res.get("ok"):
            return str(res.get("error"))
        if res["manual_lock"]:
            return f"Entorno cambiado a modo {res['mode']} (fijado hasta que escribas '/modo auto')."
        return f"Modo automatico reactivado (entorno actual: {res['mode']})."


_ROUTER_LOCK = threading.RLock()
_DEFAULT_ROUTER: Optional[ContextModeRouter] = None


def get_context_mode_router() -> ContextModeRouter:
    global _DEFAULT_ROUTER
    with _ROUTER_LOCK:
        if _DEFAULT_ROUTER is None:
            _DEFAULT_ROUTER = ContextModeRouter()
        return _DEFAULT_ROUTER
