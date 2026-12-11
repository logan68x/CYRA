# -*- coding: utf-8 -*-
"""
memory/qa_board.py — Tablón de Preguntas, Respuestas y Control Cognitivo para CYRA.

Permite registrar en tiempo real:
1. Las preguntas del usuario con su hora exacta (HH:MM:SS) y estado ("pendiente").
2. El tilde (✔) con la hora exacta en que CYRA las responde y el extracto de su respuesta.
3. Brinda a CYRA una función de consulta y resumen cognitivo para validar si un tema
   ya fue respondido, evitando repeticiones, confusiones o bucles ("CYRA tildada").
"""
from __future__ import annotations
import sys
import json
import uuid
import threading
import os
import tempfile
from pathlib import Path
from datetime import datetime


def _get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = _get_base_dir()
DATA_DIR = BASE_DIR / "config"
BOARD_FILE = DATA_DIR / "qa_board.json"
_lock = threading.RLock()

# Buffer en memoria para acceso ultra-rápido durante streaming de voz
_board_entries: list[dict] = []
_MAX_ENTRIES = 60


def _ensure_loaded():
    global _board_entries
    if _board_entries:
        return
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        if BOARD_FILE.exists():
            data = json.loads(BOARD_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                _board_entries = data[-_MAX_ENTRIES:]
    except Exception as err:
        print(f"[QA_BOARD] Error cargando tablón: {err}")
        _board_entries = []


def _persist():
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(_board_entries, indent=2, ensure_ascii=False)
        temp_path = None
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=DATA_DIR,
                                         prefix="qa_board_", suffix=".tmp", delete=False) as tf:
            temp_path = Path(tf.name)
            tf.write(payload)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(temp_path, BOARD_FILE)
    except Exception as err:
        print(f"[QA_BOARD] Error guardando tablón: {err}")


def add_question(question: str, source: str = "voice", origin: str = "unrecorded", provenance: dict | None = None) -> dict:
    """Registra una nueva pregunta del usuario en estado 'pendiente'."""
    with _lock:
        _ensure_loaded()
        now = datetime.now()
        entry_id = f"qa_{now.strftime('%H%M%S')}_{uuid.uuid4().hex[:6]}"
        entry = {
            "id": entry_id,
            "question": (question or "").strip(),
            "asked_at": now.strftime("%H:%M:%S"),
            "asked_date": now.strftime("%Y-%m-%d"),
            "status": "pending",        # "pending" | "answered"
            "answered_at": None,
            "answer_preview": "",
            "source": source,           # route, not proof the user typed/spoke it
            "origin": origin,
            "input_verification": "event_recorded_not_identity" if provenance else "not_recorded",
            "input_receipt": dict(provenance or {})
        }
        _board_entries.append(entry)
        if len(_board_entries) > _MAX_ENTRIES:
            _board_entries.pop(0)
        _persist()
        return dict(entry)


def mark_answered(answer_text: str = "", q_id: str | None = None) -> dict | None:
    """
    Marca con un tilde (✔) la pregunta como respondida y registra la hora exacta.
    Requiere q_id explícito; sin vínculo de turno no modifica el tablón.
    """
    with _lock:
        _ensure_loaded()
        now = datetime.now()
        target: dict | None = None
        
        # A reply must identify a pending question from this turn. Startup and
        # unsolicited output cannot guess an entry or overwrite answered history.
        if not q_id:return None
        for item in reversed(_board_entries):
            if item.get('id')==q_id and item.get('status')=='pending':
                target=item;break

        if target is not None:
            clean_ans = (answer_text or "").strip()
            from core.response_grounding import is_empty_answer
            if is_empty_answer(target.get("question", ""), clean_ans):
                return None
            preview = clean_ans[:180] + ("..." if len(clean_ans) > 180 else "")
            target["status"] = "answered"
            target["answered_at"] = now.strftime("%H:%M:%S")
            target["answer_preview"] = preview
            _persist()
            return dict(target)

        return None


def get_board_entries(limit: int = 40) -> list[dict]:
    """Obtiene las últimas entradas del tablón (más recientes primero)."""
    with _lock:
        _ensure_loaded()
        return [dict(e) for e in reversed(_board_entries[-limit:])]


def _awaits_clarification(entry):
    return bool((entry.get('input_receipt') or {}).get('needs_confirmation'))


def get_stats() -> dict:
    """Devuelve estadísticas del tablón para el HUD."""
    with _lock:
        _ensure_loaded()
        total = len(_board_entries)
        answered = sum(1 for e in _board_entries if e.get("status") == "answered" and not _awaits_clarification(e))
        pending = sum(1 for e in _board_entries if e.get("status")=="pending" and not _awaits_clarification(e))
        disputed = sum(1 for e in _board_entries if e.get("status")=="disputed")
        last_item = _board_entries[-1] if _board_entries else None
        return {
            "total": total,
            "answered": answered,
            "pending": pending,
            "disputed": disputed,
            "clarification": sum(1 for e in _board_entries if e.get("status")!="disputed" and _awaits_clarification(e)),
            "last_time": last_item.get("answered_at") or last_item.get("asked_at") if last_item else "--:--:--"
        }


def get_prompt_summary(limit: int = 8) -> str:
    """
    Devuelve un resumen compacto del tablón para autocontrol cognitivo de CYRA.
    Le permite saber qué preguntas ya respondió con tilde y hora.
    """
    with _lock:
        _ensure_loaded()
        recent = [e for e in _board_entries if e.get("status")!="disputed" and not _awaits_clarification(e)][-limit:]
        if not recent:
            return ""

        lines = ["[TABLÓN DE CONTROL COGNITIVO — PREGUNTAS RECIENTES]"]
        lines.append("Utilizá esta lista para no repetir respuestas y verificar el estado de tus respuestas:")
        for e in recent:
            q = e.get("question", "")[:60]
            asked = e.get("asked_at", "")
            if e.get("status") == "answered":
                ans_time = e.get("answered_at", asked)
                lines.append(f"✔ [{asked} -> {ans_time}] \"{q}\" (RESPONDIDA)")
            else:
                lines.append(f"⏳ [{asked}] \"{q}\" (PENDIENTE)")
        lines.append("[FIN DEL TABLÓN COGNITIVO]")
        return "\n".join(lines)


def clear_board():
    """Limpia el tablón."""
    global _board_entries
    with _lock:
        _board_entries = []
        _persist()
