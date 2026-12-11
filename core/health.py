# -*- coding: utf-8 -*-
"""
core/health.py — Healthcheck centralizado de CYRA (v1.0)

OBJETIVO
========
Antes el usuario sólo se enteraba de que algo no andaba cuando una acción
fallaba silenciosamente. Aquí reunimos los chequeos de los servicios externos
y locales en una sola API consultable desde:
  - La UI (sidebar con semáforo)
  - main.py al arrancar
  - Scripts de diagnóstico
  - El agente Hermes auditor

PRINCIPIOS
==========
1. Cada chequeo tiene un TIMEOUT corto (≤ 3 s) y NUNCA propaga excepciones
   hacia el caller: devuelve {"ok": bool, "detail": str, "latency_ms": float}.
2. Son idempotentes y baratos — se pueden correr cada vez que la UI se refresca.
3. NO usan dependencias pesadas (sólo urllib, pathlib, json, time).
"""
from __future__ import annotations

import json
import logging
import os
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

_LOG = logging.getLogger("cyra.health")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[health] %(levelname)s %(message)s"))
    _LOG.addHandler(_h)
    _LOG.setLevel(logging.INFO)

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"


# ---------------------------------------------------------------------------
# Helpers de I/O seguros.
# ---------------------------------------------------------------------------
def _http_ok(url: str, *, timeout: float = 2.0,
             headers: dict | None = None) -> bool:
    """Devuelve True si la URL responde 2xx/3xx en menos de `timeout` segundos."""
    req = urllib.request.Request(url, headers={"User-Agent": "CYRA-Health/1.0",
                                               **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 400
    except (urllib.error.URLError, urllib.error.HTTPError,
            socket.timeout, ConnectionRefusedError, OSError):
        return False


def _file_fresh(path: Path, *, hours: int = 24) -> bool:
    """True si el archivo existe y fue modificado en las últimas N horas."""
    try:
        return path.exists() and (time.time() - path.stat().st_mtime) < hours * 3600
    except OSError:
        return False


def _has_secret(name: str) -> bool:
    try:
        from core.config_registry import get_registry
        return bool(get_registry().get_secret(name))
    except Exception:
        return False


def _read_cyra_cfg(key_path: str, default: Any = None) -> Any:
    try:
        from core.config_registry import get_registry
        return get_registry().get(key_path, default)
    except Exception:
        return default


# ---------------------------------------------------------------------------
# Chequeos individuales.
# ---------------------------------------------------------------------------
def _check_ollama() -> dict:
    base = str(_read_cyra_cfg("ollama_url", "http://localhost:11434") or "http://localhost:11434")
    if not _http_ok(f"{base.rstrip('/')}/api/tags"):
        return {"ok": False, "detail": f"no responde en {base}",
                "latency_ms": 0.0}
    # Test rápido: ping a /api/version si está.
    t0 = time.perf_counter()
    ok = _http_ok(f"{base.rstrip('/')}/api/version", timeout=2.0)
    return {
        "ok": ok,
        "detail": f"{base} /api/version respondió"
                  if ok else f"{base} /api/tags OK pero /api/version no",
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _check_openrouter() -> dict:
    if not _has_secret("openrouter_api_key"):
        return {"ok": False, "detail": "API key no configurada", "latency_ms": 0.0}
    t0 = time.perf_counter()
    ok = _http_ok("https://openrouter.ai/api/v1/models", timeout=2.0)
    return {"ok": ok, "detail": "models endpoint OK" if ok else "models endpoint no responde",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2)}


def _check_gemini() -> dict:
    if not _has_secret("gemini_api_key"):
        return {"ok": False, "detail": "API key no configurada", "latency_ms": 0.0}
    # Sin key real no probamos el endpoint (ahorra cuota); sólo verificamos presencia.
    return {"ok": True, "detail": "API key presente", "latency_ms": 0.0}


def _check_telegram() -> dict:
    token = None
    try:
        from core.config_registry import get_registry
        token = get_registry().get_secret("telegram_bot_token")
    except Exception:
        pass
    if not token:
        return {"ok": False, "detail": "bot_token no configurado", "latency_ms": 0.0}
    t0 = time.perf_counter()
    url = f"https://api.telegram.org/bot{token}/getMe"
    try:
        with urllib.request.urlopen(url, timeout=2.0) as r:
            data = json.loads(r.read()[:512].decode("utf-8", errors="ignore"))
        return {
            "ok": bool(data.get("ok")),
            "detail": f"@{data.get('result', {}).get('username', '?')}"
                      if data.get("ok") else f"getMe no ok: {data.get('description', '')}",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": f"{type(e).__name__}", "latency_ms": 0.0}


def _check_whatsapp() -> dict:
    wa_session = BASE_DIR / "whatsapp_service" / "session"
    fresh = _file_fresh(wa_session, hours=24)
    enabled = bool(_read_cyra_cfg("whatsapp_enabled", False))
    phone = _read_cyra_cfg("whatsapp_phone")
    if not enabled:
        return {"ok": False, "detail": "whatsapp_enabled=false en config", "latency_ms": 0.0}
    if not fresh:
        return {"ok": False, "detail": f"sesión no reciente (>24h) para {phone or '?'}",
                "latency_ms": 0.0}
    return {"ok": True, "detail": f"sesión activa para {phone or '?'}", "latency_ms": 0.0}


def _check_hermes() -> dict:
    enabled = bool(_read_cyra_cfg("hermes_agent.enabled", False))
    if not enabled:
        return {"ok": False, "detail": "hermes_agent.enabled=false", "latency_ms": 0.0}
    url = str(_read_cyra_cfg("hermes_agent.url", "http://localhost:9119") or "")
    t0 = time.perf_counter()
    ok = _http_ok(url.rstrip("/") + "/healthz", timeout=2.0) if url else False
    if not ok and url:
        # Fallback: cualquier 2xx/3xx/4xx (4xx indica que el server está vivo)
        ok = _http_ok(url, timeout=1.5)
    return {
        "ok": ok,
        "detail": f"{url} reachable" if ok else f"{url} no responde",
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _check_spotify() -> dict:
    cid = None
    try:
        from core.config_registry import get_registry
        cid = get_registry().get_secret("spotify_client_id")
    except Exception:
        pass
    if not cid:
        return {"ok": False, "skipped": True, "detail": "Spotify opcional sin configurar", "latency_ms": 0.0}
    return {"ok": True, "detail": "client_id presente (OAuth pendiente de autorizar)",
            "latency_ms": 0.0}


def _check_google() -> dict:
    creds = CONFIG_DIR / "google_credentials.json"
    return {"ok": creds.exists(),
            "detail": "google_credentials.json presente" if creds.exists()
                      else "google_credentials.json faltante",
            "latency_ms": 0.0}


def _check_storage() -> dict:
    """Disco y permisos de escritura sobre BASE_DIR."""
    t0 = time.perf_counter()
    try:
        probe = BASE_DIR / "logs" / ".health_probe"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return {"ok": True, "detail": f"escribible en {BASE_DIR}",
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "detail": f"no escribible: {e}", "latency_ms": 0.0}


def _check_internet() -> dict:
    t0 = time.perf_counter()
    ok = _http_ok("https://www.google.com/generate_204", timeout=2.0)
    return {"ok": ok, "detail": "conectividad OK" if ok else "sin internet",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2)}


# ---------------------------------------------------------------------------
# Tabla de servicios.
# ---------------------------------------------------------------------------
CHECKS: dict[str, Callable[[], dict]] = {
    "internet":     _check_internet,
    "storage":      _check_storage,
    "ollama":       _check_ollama,
    "openrouter":   _check_openrouter,
    "gemini":       _check_gemini,
    "telegram":     _check_telegram,
    "whatsapp":     _check_whatsapp,
    "hermes_agent": _check_hermes,
    "spotify":      _check_spotify,
    "google":       _check_google,
}


def service_status(name: str) -> dict:
    """Estado de un servicio individual."""
    fn = CHECKS.get(name)
    if not fn:
        return {"ok": False, "detail": f"unknown service '{name}'", "latency_ms": 0.0}
    t0 = time.perf_counter()
    out = fn()
    if "latency_ms" not in out:
        out["latency_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    out["service"] = name
    return out


def all_statuses() -> dict[str, dict]:
    """Estado de todos los servicios."""
    return {name: service_status(name) for name in CHECKS}


def scoreboard() -> dict:
    """Resumen ejecutivo: cuántas cosas están OK."""
    statuses = all_statuses()
    checked = [v for v in statuses.values() if not v.get("skipped")]
    total = len(checked)
    ok_count = sum(1 for v in checked if v.get("ok"))
    return {
        "ok_count": ok_count,
        "total": total,
        "ok_ratio": round(ok_count / total, 3) if total else 1.0,
        "all_ok": ok_count == total,
        "statuses": statuses,
        "skipped_count": len(statuses) - total,
    }


__all__ = [
    "CHECKS",
    "service_status",
    "all_statuses",
    "scoreboard",
]
