# -*- coding: utf-8 -*-
"""core/model_settings.py — Fuente única para configuración de Modelos & APIs.

Separa estrictamente:
  1. Secretos de proveedores (`api_keys.enc` vía ConfigRegistry + respaldo legacy).
  2. Preferencias de modelos y enrutado (`cyra_config.json` como fuente canónica).
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
_WRITE_LOCK = threading.RLock()

PROVIDER_KEY_MAP: dict[str, str] = {
    "gemini": "gemini_api_key",
    "openrouter": "openrouter_api_key",
    "groq": "groq_api_key",
    "openai": "openai_api_key",
    "anthropic": "anthropic_api_key",
    "deepseek": "deepseek_api_key",
}

SECRET_KEYS: tuple[str, ...] = (
    "gemini_api_key",
    "openrouter_api_key",
    "groq_api_key",
    "openai_api_key",
    "anthropic_api_key",
    "deepseek_api_key",
    "weather_api_key",
    "telegram_bot_token",
    "telegram_sales_bot_token",
    "instagram_access_token",
    "spotify_client_id",
    "spotify_client_secret",
)

DEFAULT_TASK_ROUTING: dict[str, str] = {
    "code": "ollama-coder",
    "reasoning": "ollama-reasoner",
    "creative": "claude-sonnet",
    "fast": "gemini-flash-lite",
}

MODEL_PREFERENCE_KEYS: frozenset[str] = frozenset({
    "default_ai_model",
    "auto_model_routing",
    "chat_model_provider",
    "chat_model_name",
    "task_routing",
    "ollama_url",
    "ollama_enabled",
    "ollama_model_cognitive",
    "ollama_model_coder",
    "ollama_model_reasoner",
    "omniroute",
    "hermes_agent",
    "custom_model_providers",
})


def _read_json(path: Path) -> dict[str, Any]:
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _registry_if_default(config_dir: Path | None):
    if config_dir is not None:
        try:
            if config_dir.resolve() != (BASE_DIR / "config").resolve():
                return None
        except OSError:
            return None
    try:
        from core.config_registry import get_registry

        return get_registry()
    except Exception:
        return None


def load_merged_model_config(config_dir: Path | None = None) -> dict[str, Any]:
    """Carga configuración combinada dando prioridad a cyra_config.json y ConfigRegistry."""
    cdir = Path(config_dir) if config_dir else (BASE_DIR / "config")
    api_cfg = _read_json(cdir / "api_keys.json")
    cyra_cfg = _read_json(cdir / "cyra_config.json")

    merged: dict[str, Any] = {}
    merged.update(api_cfg)
    # cyra_config.json manda para preferencias no-secretas (evita sobrescritura por copias viejas).
    for key, value in cyra_cfg.items():
        if key in SECRET_KEYS and not str(value or "").strip():
            continue
        merged[key] = value

    reg = _registry_if_default(cdir)
    if reg is not None:
        for secret_key in SECRET_KEYS:
            if not str(merged.get(secret_key) or "").strip():
                val = reg.get_secret(secret_key)
                if val:
                    merged[secret_key] = str(val).strip()
    return merged


def save_model_preferences(
    updates: dict[str, Any],
    config_dir: Path | None = None,
    sync_legacy_api_keys: bool = True,
) -> dict[str, Any]:
    """Guarda preferencias no-secretas de modelos en cyra_config.json (y espejo legacy)."""
    cdir = Path(config_dir) if config_dir else (BASE_DIR / "config")
    clean = {k: v for k, v in (updates or {}).items() if k not in SECRET_KEYS}
    with _WRITE_LOCK:
        cyra_path = cdir / "cyra_config.json"
        cyra_cfg = _read_json(cyra_path)
        cyra_cfg.update(clean)
        _write_json_atomic(cyra_path, cyra_cfg)

        if sync_legacy_api_keys:
            api_path = cdir / "api_keys.json"
            if api_path.exists():
                api_cfg = _read_json(api_path)
                api_cfg.update(clean)
                _write_json_atomic(api_path, api_cfg)

    reg = _registry_if_default(cdir)
    if reg is not None:
        try:
            reg.invalidate()
        except Exception:
            pass
    return cyra_cfg


def save_provider_secrets(
    secrets_by_key: dict[str, str],
    config_dir: Path | None = None,
) -> dict[str, Any]:
    """Guarda API keys cifradas en ConfigRegistry sin propagarlas a cyra_config.json."""
    cdir = Path(config_dir) if config_dir else (BASE_DIR / "config")
    cleaned = {
        k: str(v or "").strip()
        for k, v in (secrets_by_key or {}).items()
        if k in SECRET_KEYS and v is not None
    }
    reg = _registry_if_default(cdir)
    if reg is not None:
        for key, value in cleaned.items():
            if value:
                reg.set_secret(key, value)
            elif hasattr(reg, "delete_secret"):
                try:
                    reg.delete_secret(key)
                except Exception:
                    pass

    with _WRITE_LOCK:
        api_path = cdir / "api_keys.json"
        api_cfg = _read_json(api_path)
        for key, value in cleaned.items():
            if value:
                api_cfg[key] = value
            else:
                api_cfg.pop(key, None)
        _write_json_atomic(api_path, api_cfg)
    return api_cfg


def delete_provider_secrets(
    keys: list[str] | tuple[str, ...],
    config_dir: Path | None = None,
) -> dict[str, Any]:
    """Elimina API keys de ConfigRegistry, api_keys.json y copias heredadas en cyra_config.json."""
    cdir = Path(config_dir) if config_dir else (BASE_DIR / "config")
    target_keys = [str(k) for k in (keys or ()) if k]

    reg = _registry_if_default(cdir)
    if reg is not None and hasattr(reg, "delete_secret"):
        for key in target_keys:
            try:
                reg.delete_secret(key)
            except Exception:
                pass

    with _WRITE_LOCK:
        api_path = cdir / "api_keys.json"
        api_cfg = _read_json(api_path)
        for key in target_keys:
            api_cfg.pop(key, None)
        _write_json_atomic(api_path, api_cfg)

        cyra_path = cdir / "cyra_config.json"
        if cyra_path.exists():
            cyra_cfg = _read_json(cyra_path)
            changed = False
            for key in target_keys:
                if key in cyra_cfg:
                    cyra_cfg.pop(key, None)
                    changed = True
            if changed:
                _write_json_atomic(cyra_path, cyra_cfg)
    return api_cfg


def get_structured_models_config(config_dir: Path | None = None) -> dict[str, Any]:
    """Devuelve vista estructurada y sin secretos de la configuración de Modelos & APIs."""
    cfg = load_merged_model_config(config_dir)
    task_routing = dict(DEFAULT_TASK_ROUTING)
    raw_routing = cfg.get("task_routing")
    if isinstance(raw_routing, dict):
        for k, v in raw_routing.items():
            if v:
                task_routing[str(k)] = str(v)

    omni_cfg = cfg.get("omniroute") if isinstance(cfg.get("omniroute"), dict) else {}
    hermes_cfg = cfg.get("hermes_agent") if isinstance(cfg.get("hermes_agent"), dict) else {}
    api_providers = {
        pid: {
            "secret_key": secret_key,
            "configured": bool(str(cfg.get(secret_key) or "").strip()),
        }
        for pid, secret_key in PROVIDER_KEY_MAP.items()
    }
    return {
        "ok": True,
        "active_chat": {
            "provider": str(cfg.get("chat_model_provider") or "gemini"),
            "model": str(cfg.get("chat_model_name") or "gemini-3.8-flash"),
            "default_ai_model": str(cfg.get("default_ai_model") or "gemini-flash"),
            "auto_model_routing": bool(cfg.get("auto_model_routing", True)),
        },
        "task_routing": task_routing,
        "local_engines": {
            "ollama": {
                "enabled": bool(cfg.get("ollama_enabled", True)),
                "url": str(cfg.get("ollama_url") or "http://localhost:11434"),
                "models": {
                    "cognitive": str(cfg.get("ollama_model_cognitive") or ""),
                    "coder": str(cfg.get("ollama_model_coder") or ""),
                    "reasoner": str(cfg.get("ollama_model_reasoner") or ""),
                },
            },
            "omniroute": {
                "enabled": bool(omni_cfg.get("enabled", False)),
                "url": str(omni_cfg.get("url") or "http://localhost:20128"),
            },
            "hermes": {
                "enabled": bool(hermes_cfg.get("enabled", False)),
                "url": str(hermes_cfg.get("url") or "http://127.0.0.1:9119"),
            },
        },
        "api_providers": api_providers,
        "custom_providers_count": len(cfg.get("custom_model_providers") or []),
        "storage_layout": {
            "preferences_canonical": "config/cyra_config.json",
            "secrets_canonical": "config/api_keys.enc (via ConfigRegistry)",
        },
    }
