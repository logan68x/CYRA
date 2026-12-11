# -*- coding: utf-8 -*-
"""Catálogo persistente y descubrimiento de modelos para CYRA."""

from __future__ import annotations

import json
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "api_keys.json"
CYRA_CONFIG_FILE = BASE_DIR / "config" / "cyra_config.json"
DB_FILE = BASE_DIR / "storage" / "model_catalog.db"

BUILTIN_MODELS = (
    {"id": "gemini-flash", "provider": "gemini", "name": "gemini-3.8-flash", "display": "Gemini 3.8 Flash", "capability": 8, "free": True, "local": False},
    {"id": "gemini-flash-lite", "provider": "gemini", "name": "gemini-3.5-flash-lite", "display": "Gemini 3.5 Flash Lite", "capability": 7, "free": True, "local": False},
    {"id": "gemini-pro", "provider": "openrouter", "name": "google/gemini-3.1-pro-preview", "display": "Gemini 3.1 Pro", "capability": 10, "free": False, "local": False},
    {"id": "claude-sonnet", "provider": "openrouter", "name": "anthropic/claude-sonnet-4-5", "display": "Claude Sonnet 4.5", "capability": 10, "free": False, "local": False},
    {"id": "claude-haiku", "provider": "openrouter", "name": "anthropic/claude-haiku-3-5", "display": "Claude Haiku 3.5", "capability": 7, "free": False, "local": False},
    {"id": "gpt-4o", "provider": "openrouter", "name": "openai/gpt-4o", "display": "GPT-4o", "capability": 9, "free": False, "local": False},
    {"id": "gpt-4o-mini", "provider": "openrouter", "name": "openai/gpt-4o-mini", "display": "GPT-4o Mini", "capability": 7, "free": False, "local": False},
    {"id": "deepseek-r1", "provider": "openrouter", "name": "deepseek/deepseek-r1", "display": "DeepSeek R1", "capability": 10, "free": False, "local": False},
    {"id": "groq-llama", "provider": "groq", "name": "llama-3.3-70b-versatile", "display": "Groq Llama 3.3 70B", "capability": 8, "free": True, "local": False},
)


def _load_config() -> dict[str, Any]:
    result: dict[str, Any] = {}
    for path in (CONFIG_FILE, CYRA_CONFIG_FILE):
        try:
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    for k, v in data.items():
                        if k.endswith("_api_key") and not str(v or "").strip():
                            continue
                        result[k] = v
        except Exception:
            continue
    try:
        from core.config_registry import get_registry

        reg = get_registry()
        for key in (
            "gemini_api_key",
            "openrouter_api_key",
            "groq_api_key",
            "openai_api_key",
            "anthropic_api_key",
            "deepseek_api_key",
        ):
            if not str(result.get(key) or "").strip():
                val = reg.get_secret(key) or reg.get(key)
                if val:
                    result[key] = str(val).strip()
    except Exception:
        pass
    return result


def _connect() -> sqlite3.Connection:
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("""
        CREATE TABLE IF NOT EXISTS models (
            id TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            model_name TEXT NOT NULL,
            display_name TEXT NOT NULL,
            source TEXT NOT NULL,
            available INTEGER NOT NULL DEFAULT 0,
            free_tier INTEGER NOT NULL DEFAULT 0,
            is_local INTEGER NOT NULL DEFAULT 0,
            capability INTEGER NOT NULL DEFAULT 5,
            latency_ms INTEGER,
            base_url TEXT,
            last_error TEXT,
            last_checked TEXT NOT NULL,
            metadata TEXT NOT NULL DEFAULT '{}'
        )
    """)
    conn.commit()
    return conn


def _request_json(url: str, api_key: str = "", timeout: float = 4.0) -> tuple[Any, int]:
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    started = time.perf_counter()
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload, max(1, round((time.perf_counter() - started) * 1000))


def _model_names(payload: Any) -> list[str]:
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = payload.get("data") or payload.get("models") or payload.get("items") or []
    else:
        items = []
    names: list[str] = []
    for item in items:
        if isinstance(item, str):
            name = item
        elif isinstance(item, dict):
            name = item.get("id") or item.get("name") or item.get("model")
        else:
            name = ""
        if name and str(name) not in names:
            names.append(str(name))
    return names


def _capability(name: str, configured: int | None = None) -> int:
    if configured is not None:
        return max(1, min(10, int(configured)))
    lower = name.lower()
    if any(token in lower for token in ("405b", "235b", "70b", "72b", "reason", "pro", "opus")):
        return 10
    if any(token in lower for token in ("32b", "35b", "34b", "sonnet", "coder")):
        return 9
    if any(token in lower for token in ("14b", "12b", "flash", "8x7b")):
        return 8
    if any(token in lower for token in ("8b", "7b", "mini", "haiku")):
        return 7
    if any(token in lower for token in ("3b", "1b", "small")):
        return 5
    return 6


def _upsert(conn: sqlite3.Connection, item: dict[str, Any]) -> None:
    conn.execute("""
        INSERT INTO models (id, provider, model_name, display_name, source, available,
            free_tier, is_local, capability, latency_ms, base_url, last_error,
            last_checked, metadata)
        VALUES (:id, :provider, :model_name, :display_name, :source, :available,
            :free_tier, :is_local, :capability, :latency_ms, :base_url, :last_error,
            :last_checked, :metadata)
        ON CONFLICT(id) DO UPDATE SET
            provider=excluded.provider, model_name=excluded.model_name,
            display_name=excluded.display_name, source=excluded.source,
            available=excluded.available, free_tier=excluded.free_tier,
            is_local=excluded.is_local, capability=excluded.capability,
            latency_ms=excluded.latency_ms, base_url=excluded.base_url,
            last_error=excluded.last_error, last_checked=excluded.last_checked,
            metadata=excluded.metadata
    """, item)


def _record(
    model_id: str, provider: str, name: str, display: str, source: str,
    available: bool, free: bool, local: bool, capability: int,
    latency: int | None = None, base_url: str = "", error: str = "",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": model_id, "provider": provider, "model_name": name,
        "display_name": display, "source": source, "available": int(available),
        "free_tier": int(free), "is_local": int(local),
        "capability": capability, "latency_ms": latency, "base_url": base_url,
        "last_error": error[:500],
        "last_checked": datetime.now(timezone.utc).isoformat(),
        "metadata": json.dumps(metadata or {}, ensure_ascii=False),
    }


def refresh_catalog() -> dict[str, Any]:
    """Descubre modelos conectados y actualiza la base de datos local."""
    cfg = _load_config()
    discovered: list[dict[str, Any]] = []

    key_by_provider = {
        "gemini": cfg.get("gemini_api_key", ""),
        "openrouter": cfg.get("openrouter_api_key", ""),
        "groq": cfg.get("groq_api_key", ""),
    }
    for model in BUILTIN_MODELS:
        available = bool(key_by_provider.get(model["provider"]))
        if not available:
            # Proveedor de API sin clave: no se registra ni aparece como proveedor.
            continue
        discovered.append(_record(
            model["id"], model["provider"], model["name"], model["display"],
            "builtin", True, model["free"], model["local"], model["capability"],
        ))

    ollama_url = str(cfg.get("ollama_url") or "http://localhost:11434").rstrip("/")
    try:
        payload, latency = _request_json(f"{ollama_url}/api/tags", timeout=2.5)
        for name in _model_names(payload):
            discovered.append(_record(
                f"ollama::{name}", "ollama", name, f"{name} (Ollama local)",
                "ollama", True, True, True, _capability(name), latency, ollama_url,
            ))
    except Exception as exc:
        for role in ("cognitive", "coder", "reasoner"):
            name = str(cfg.get(f"ollama_model_{role}") or "").strip()
            if name:
                discovered.append(_record(
                    f"ollama::{name}", "ollama", name, f"{name} (Ollama local)",
                    "ollama", False, True, True, _capability(name), base_url=ollama_url,
                    error=str(exc),
                ))

    # OmniRoute is a first-class local router. It remains visible even while
    # offline so the configuration screen can explain its actual state.
    omni_cfg = cfg.get("omniroute") if isinstance(cfg.get("omniroute"), dict) else {}
    if not omni_cfg.get("enabled", True):
        # Deshabilitado/eliminado: no se descubre nada del router local.
        omni_cfg = {}
    else:
        omni_base = str(omni_cfg.get("url") or "http://localhost:20128").rstrip("/")
        omni_error = ""
        omni_names: list[str] = []
        omni_latency = None
        try:
            payload, omni_latency = _request_json(omni_base + "/v1/models", str(omni_cfg.get("api_key") or ""), 3.0)
            omni_names = _model_names(payload)
        except Exception as exc:
            omni_error = str(exc)
        try:
            from core.omniroute_auth import get_omniroute_token
            omni_client_token = str(omni_cfg.get("api_key") or get_omniroute_token() or "")
        except Exception:
            omni_client_token = str(omni_cfg.get("api_key") or "")
        omni_query_ready = bool(omni_names and omni_client_token)
        if omni_names and not omni_client_token:
            omni_error = "Servidor activo; falta autorizar un token cliente para CYRA."
        for name in omni_names or ["auto-free"]:
            normalized_name = name.lower()
            verified_free = any(marker in normalized_name for marker in (":free", "/free", "free/", "free-", "-free"))
            discovered.append(_record(
                f"custom::omniroute::{name}", "omniroute", name, f"{name} (OmniRoute local)",
                "custom", omni_query_ready, verified_free, True, _capability(name), omni_latency,
                omni_base, omni_error, {"provider_type": "openai_compatible", "cost_verified": verified_free, "server_online": bool(omni_names)},
            ))

    hermes = cfg.get("hermes_agent") if isinstance(cfg.get("hermes_agent"), dict) else {}
    if hermes and hermes.get("enabled"):
        base = str(hermes.get("url") or "http://127.0.0.1:9119").rstrip("/")
        last_error = ""
        for endpoint in ("/api/models", "/v1/models", "/models"):
            try:
                payload, latency = _request_json(base + endpoint, str(hermes.get("api_key") or ""), 3.0)
                names = _model_names(payload)
                if names:
                    for name in names:
                        discovered.append(_record(
                            f"hermes::{name}", "hermes", name, f"{name} (Hermes)",
                            "hermes", True, bool(hermes.get("free_tier", True)),
                            "localhost" in base or "127.0.0.1" in base,
                            _capability(name), latency, base,
                        ))
                    break
            except Exception as exc:
                last_error = str(exc)
        if not any(item["provider"] == "hermes" for item in discovered):
            configured_models = hermes.get("models") or []
            for entry in configured_models:
                name = entry if isinstance(entry, str) else entry.get("id") or entry.get("name")
                if name:
                    discovered.append(_record(
                        f"hermes::{name}", "hermes", str(name), f"{name} (Hermes)",
                        "hermes", False, bool(hermes.get("free_tier", True)),
                        "localhost" in base or "127.0.0.1" in base,
                        _capability(str(name)), base_url=base, error=last_error,
                    ))

    for provider in cfg.get("custom_model_providers", []) or []:
        if not isinstance(provider, dict) or not provider.get("enabled", True):
            continue
        provider_id = str(provider.get("id") or provider.get("name") or "custom").strip()
        base = str(provider.get("base_url") or "").rstrip("/")
        endpoint = base + ("/models" if base.endswith("/v1") else "/v1/models")
        names: list[str] = []
        latency = None
        error = ""
        try:
            payload, latency = _request_json(endpoint, str(provider.get("api_key") or ""), 4.0)
            names = _model_names(payload)
        except Exception as exc:
            error = str(exc)
        configured = provider.get("models") or []
        for entry in configured:
            name = entry if isinstance(entry, str) else entry.get("id") or entry.get("name")
            if name and str(name) not in names:
                names.append(str(name))
        for name in names:
            discovered.append(_record(
                f"custom::{provider_id}::{name}", provider_id, name,
                f"{name} ({provider.get('name') or provider_id})", "custom",
                not bool(error), bool(provider.get("free_tier", False)),
                bool(provider.get("is_local", False)) or "localhost" in base or "127.0.0.1" in base,
                _capability(name, provider.get("capability")), latency, base, error,
                {"provider_type": provider.get("type", "openai_compatible")},
            ))

    with _connect() as conn:
        conn.execute("UPDATE models SET available=0, last_error='No detectado en la última revisión'")
        for item in discovered:
            _upsert(conn, item)
        # Limpiar modelos/proveedores que ya no se descubren (eliminados de la
        # configuración o deshabilitados) para que no sigan apareciendo.
        if discovered:
            placeholders = ",".join("?" for _ in discovered)
            conn.execute(f"DELETE FROM models WHERE id NOT IN ({placeholders})", [item["id"] for item in discovered])
        conn.commit()
    models = list_models()
    return {"ok": True, "models": models, "available": sum(1 for item in models if item["available"])}


def _score(item: dict[str, Any]) -> float:
    if not item.get("available"):
        return -1
    latency = item.get("latency_ms")
    speed = 20 if latency is None else max(0, 30 - min(30, latency / 100))
    return (100 if item.get("free_tier") else 0) + int(item.get("capability") or 0) * 10 + speed + (8 if item.get("is_local") else 0)


def list_models(available_only: bool = False) -> list[dict[str, Any]]:
    with _connect() as conn:
        sql = "SELECT * FROM models" + (" WHERE available=1" if available_only else "")
        rows = [dict(row) for row in conn.execute(sql).fetchall()]
    for row in rows:
        row["available"] = bool(row["available"])
        row["free_tier"] = bool(row["free_tier"])
        row["is_local"] = bool(row["is_local"])
        row["status"] = "DISPONIBLE" if row["available"] else "NO DISPONIBLE"
        row["score"] = round(_score(row), 1)
        try:
            row["metadata"] = json.loads(row.get("metadata") or "{}")
        except Exception:
            row["metadata"] = {}
    return sorted(rows, key=lambda item: (item["available"], item["score"], item["display_name"]), reverse=True)


def best_models(limit: int = 8) -> list[dict[str, Any]]:
    return list_models(available_only=True)[:max(1, limit)]


def get_model(model_id: str) -> dict[str, Any] | None:
    return next((item for item in list_models() if item["id"] == model_id), None)
