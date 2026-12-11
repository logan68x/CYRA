# -*- coding: utf-8 -*-
"""
core/audit.py — Audit log estructurado de CYRA (v1.0)

OBJETIVO
========
Reemplazar los logs texto plano (CYRA.log, cyra_runtime.log) por un único
flujo JSONL con categorías consultable, redactable y filtrable.

FORMATO
=======
Cada línea es un JSON con:
    {
        "ts": 1718280000.123,        # unix epoch seconds (float, ms precision)
        "id": "uuid4",
        "category": "tool_call",      # tool_call | config_change | auth_event |
                                      # service_health | system_event | user_action
        ...campos específicos...
    }

CATEGORÍAS Y CAMPOS
===================
- tool_call:       tool, module, args, result, ok, duration_ms, error
- config_change:   key, old_value, new_value, by
- auth_event:      provider, uid, action, ok
- service_health:  service, ok, detail, latency_ms
- system_event:    kind (startup|shutdown|crash), detail
- user_action:     action, args (interfaz)

ROBUSTEZ
========
- Append-only en logs/audit.jsonl.
- Rotación simple al alcanzar 5 MB (mantiene últimos 3 archivos).
- Si el filesystem está lleno o falla la escritura: WARNING + buffer en memoria
  con flush al recuperar. NUNCA debe romper el flujo principal.
- Redacción automática de claves que parezcan secretos (api_key, token,
  secret, password).
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

_LOG = logging.getLogger("cyra.audit")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[audit] %(levelname)s %(message)s"))
    _LOG.addHandler(_h)
    _LOG.setLevel(logging.INFO)

BASE_DIR = Path(__file__).resolve().parent.parent
AUDIT_PATH = BASE_DIR / "logs" / "audit.jsonl"
ROTATE_BYTES = 5 * 1024 * 1024   # 5 MB
KEEP_ROTATED = 3

_lock = threading.Lock()
_inmem_buffer: list[str] = []

_SECRET_HINTS = ("api_key", "token", "secret", "password", "credential",
                "access_token", "refresh_token", "bearer")
# Patrones comunes de secretos en el VALOR (heurística adicional).
_SECRET_VALUE_RE = (
    r"^sk-[A-Za-z0-9_\-]{16,}",       # OpenAI / Anthropic / muchos SaaS
    r"^AIza[0-9A-Za-z_\-]{20,}",      # Google API key
    r"^xox[baprs]-[0-9A-Za-z\-]+",   # Slack
    r"^ghp_[A-Za-z0-9]{20,}",         # GitHub PAT
    r"^AKIA[0-9A-Z]{16}",             # AWS access key
    r"^nvapi-[A-Za-z0-9_\-]{16,}",    # NVIDIA NIM
)
import re as _re
_SECRET_VALUE_PATTERNS = [_re.compile(p) for p in _SECRET_VALUE_RE]


def _looks_like_secret_value(v: Any) -> bool:
    s = str(v or "")
    if not s:
        return False
    for pat in _SECRET_VALUE_PATTERNS:
        if pat.match(s):
            return True
    return False


def _redact(key: str, value: Any, *, parent_key: str = "") -> Any:
    """Redacta secretos basándose en:

    1. Nombre del campo (key) → contiene hints como api_key, token, secret.
    2. Nombre del campo PADRE (parent_key) en categorías conocidas
       (old_value, new_value, value, raw, body, payload) — útil cuando
       el campo inmediato no es descriptivo.
    3. Valor que matchea patrones conocidos (sk-, AIza, xoxb-, ghp_, etc.).
    """
    if isinstance(value, dict):
        return {k: _redact(str(k), v, parent_key=key) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact("", v, parent_key=key) for v in value]

    key_lc = (key or "").lower()
    parent_lc = (parent_key or "").lower()

    # Regla 1: la propia clave ya es sospechosa.
    if any(h in key_lc for h in _SECRET_HINTS):
        return "***REDACTED***"
    # Regla 2: el campo padre sugiere que el valor es un secreto.
    if parent_lc in {"old_value", "new_value", "value", "raw",
                     "body", "payload", "credential"} and \
       _looks_like_secret_value(value):
        return "***REDACTED***"
    # Regla 3: valor que matchea patrón aunque el nombre sea inocuo.
    if _looks_like_secret_value(value):
        return "***REDACTED***"
    return value


def _maybe_rotate() -> None:
    try:
        if not AUDIT_PATH.exists():
            return
        if AUDIT_PATH.stat().st_size < ROTATE_BYTES:
            return
        # Rotar logs/audit.jsonl.N → .N+1; eliminar los > KEEP_ROTATED.
        for i in range(KEEP_ROTATED, 0, -1):
            src = AUDIT_PATH.with_suffix(AUDIT_PATH.suffix + f".{i}")
            if src.exists():
                if i == KEEP_ROTATED:
                    src.unlink()
                else:
                    dst = AUDIT_PATH.with_suffix(AUDIT_PATH.suffix + f".{i+1}")
                    os.replace(src, dst)
        os.replace(AUDIT_PATH, AUDIT_PATH.with_suffix(AUDIT_PATH.suffix + ".1"))
    except Exception as e:
        _LOG.warning("Rotación de audit.jsonl falló: %s", e)


def _safe_write(line: str) -> bool:
    """Intenta escribir; si falla, acumula en memoria para próximo intento."""
    global _inmem_buffer
    try:
        AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with AUDIT_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
            # Vaciar buffer si había escrituras pendientes.
            if _inmem_buffer:
                for prev in _inmem_buffer:
                    f.write(prev + "\n")
                _inmem_buffer.clear()
        _maybe_rotate()
        return True
    except Exception as e:
        _LOG.warning("audit.jsonl no escribible (%s) — buffer en memoria (%d)",
                     e, len(_inmem_buffer) + 1)
        if len(_inmem_buffer) < 500:
            _inmem_buffer.append(line)
        return False


# ---------------------------------------------------------------------------
# API pública.
# ---------------------------------------------------------------------------
_VALID_CATEGORIES = {
    "tool_call", "config_change", "auth_event",
    "service_health", "system_event", "user_action",
    "model_usage",   # Sprint 5 / Punto 1: registro de uso de modelos.
}


def log_event(category: str, **fields: Any) -> bool:
    """Registra un evento. Devuelve True si se persistió."""
    if category not in _VALID_CATEGORIES:
        _LOG.warning("categoría desconocida '%s' — uso 'system_event' como fallback",
                     category)
        category = "system_event"
    payload: dict[str, Any] = {
        "ts": round(time.time(), 3),
        "id": str(uuid.uuid4()),
        "category": category,
    }
    for k, v in fields.items():
        # parent_key = nombre del campo top-level → pistas para _redact.
        payload[k] = _redact("", v, parent_key=str(k))
    line = json.dumps(payload, ensure_ascii=False, default=str)
    with _lock:
        return _safe_write(line)


def recent(n: int = 50, *, category: Optional[str] = None) -> list[dict]:
    """Lee los últimos N eventos. Útil para vista web."""
    if not AUDIT_PATH.exists():
        return []
    try:
        with AUDIT_PATH.open("rb") as f:
            # Leemos desde el final hacia atrás, simple para archivos no enormes.
            data = f.read()
        # Concatenar también los rotados (.1, .2, .3) si existen.
        rotated = []
        for i in range(1, KEEP_ROTATED + 1):
            p = AUDIT_PATH.with_suffix(AUDIT_PATH.suffix + f".{i}")
            if p.exists():
                try:
                    rotated.append(p.read_bytes())
                except Exception:
                    pass
        chunks = rotated + [data]
        lines: list[str] = []
        for chunk in chunks:
            for line in chunk.decode("utf-8", errors="ignore").splitlines():
                if line.strip():
                    lines.append(line)
        # Tomar las últimas N.
        lines = lines[-max(1, n) * 5:]  # margen por filtrado
        out: list[dict] = []
        for ln in reversed(lines):
            try:
                evt = json.loads(ln)
            except Exception:
                continue
            if category and evt.get("category") != category:
                continue
            out.append(evt)
            if len(out) >= n:
                break
        return out
    except Exception as e:
        _LOG.warning("recent() falló: %s", e)
        return []


def audit_path() -> Path:
    return AUDIT_PATH


__all__ = ["log_event", "recent", "audit_path", "ROTATE_BYTES", "KEEP_ROTATED"]
