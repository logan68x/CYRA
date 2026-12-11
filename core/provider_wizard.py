# -*- coding: utf-8 -*-
"""
core/provider_wizard.py — Selección de provider de IA al primer arranque (Sprint 6).

OBJETIVO
========
Hasta Sprint 5, el usuario tenía que editar `cyra_config.json` a mano para
elegir su provider principal. Esto era fricción y propenso a errores. El
wizard simplifica esto:

1. Detecta qué providers tienen credenciales válidas.
2. Si ninguno está configurado, presenta al usuario una lista.
3. La elección se persiste en `cyra_config.json → provider_wizard.chosen`.
4. `core.ai_router` lee esa elección como `default_ai_model` preferido.

PROVIDERS SOPORTADOS (pares iguales)
====================================
- gemini:        Google Gemini directo (clave gemini_api_key).
- openrouter:    OpenRouter.ai cloud (clave openrouter_api_key).
- opencode-go:   OpenCode Go / 9ROUUTER local (endpoint custom_model_providers).
- nine-router:   Alias histórico de opencode-go (mismo endpoint).
- ollama:        Ollama local (endpoint http://localhost:11434).
- groq:          Groq Cloud (clave groq_api_key).

DISENO
======
El módulo es 100% aditivo. NO reemplaza nada. Si `provider_wizard.chosen`
está seteado, lo usa; si no, el comportamiento legacy de `core/ai_router.py`
sigue intacto.

USO
===
    from core.provider_wizard import (
        detect_providers, choose_provider, is_wizard_done,
        mark_wizard_done, get_chosen, set_chosen,
    )

    available = detect_providers()
    # → [{"id": "gemini", "display": "Gemini 2.5 Flash", "available": True,
    #     "reason": "API key presente", "is_local": False}, ...]

    if not is_wizard_done():
        # La UI debería mostrar la lista y llamar choose_provider(name).
        chosen = available[0]["id"]   # fallback automático al primero disponible
        choose_provider(chosen)
        mark_wizard_done()

    # core.ai_router usará get_chosen() como default_ai_model.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import urllib.request
from pathlib import Path
from typing import Any

_LOG = logging.getLogger("cyra.provider_wizard")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[provider_wizard] %(levelname)s %(message)s"))
    _LOG.addHandler(_h)
    _LOG.setLevel(logging.INFO)

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "cyra_config.json"

# Lock para escrituras concurrentes en cyra_config.json.
_write_lock = threading.Lock()

# Definición de providers. El orden aquí define el orden de aparición en el wizard.
PROVIDERS: list[dict] = [
    {
        "id": "gemini",
        "display": "Gemini 3.8 Flash (Google)",
        "secret": "gemini_api_key",
        "hint": "Generá una API key en https://aistudio.google.com.",
        "is_local": False,
        "free_tier": True,
    },
    {
        "id": "openrouter",
        "display": "OpenRouter.ai (cloud)",
        "secret": "openrouter_api_key",
        "hint": "Creá una cuenta en https://openrouter.ai y generá una key.",
        "is_local": False,
        "free_tier": False,
    },
    {
        "id": "opencode-go",
        "display": "OpenCode Go / 9ROUUTER (local)",
        "secret": None,         # se valida con HTTP probe, no API key
        "hint": "Endpoint local: http://localhost:20128/v1. Activá el servidor 9ROUTER u OpenCode Go.",
        "is_local": True,
        "free_tier": True,
        "endpoint_keys": ("custom_model_providers", "omniroute"),
    },
    {
        "id": "nine-router",
        "display": "9 Router (alias histórico, mismo endpoint que OpenCode Go)",
        "secret": None,
        "hint": "Alias histórico. Si usás 9ROUTER, elegí opencode-go que apunta al mismo endpoint.",
        "is_local": True,
        "free_tier": True,
        "endpoint_keys": ("custom_model_providers", "omniroute"),
        "alias_of": "opencode-go",
    },
    {
        "id": "ollama",
        "display": "Ollama Local",
        "secret": None,
        "hint": "Asegurate de que Ollama esté corriendo en http://localhost:11434.",
        "is_local": True,
        "free_tier": True,
        "endpoint_keys": ("ollama",),
    },
    {
        "id": "groq",
        "display": "Groq (cloud, ultra-rápido)",
        "secret": "groq_api_key",
        "hint": "Creá una cuenta en https://console.groq.com y generá una key.",
        "is_local": False,
        "free_tier": True,
    },
]

# Map: provider_id → default_ai_model en AVAILABLE_MODELS de core.ai_router.
# Si el provider no tiene un modelo directo, usamos TASK_ROUTING como fallback.
PROVIDER_TO_DEFAULT_MODEL: dict[str, str] = {
    "gemini":       "gemini-flash",
    "openrouter":   "claude-sonnet",
    "opencode-go":  "openrouter-local",
    "nine-router":  "openrouter-local",   # alias
    "ollama":       "ollama-cognitive",
    "groq":         "groq-llama",
}


# ---------------------------------------------------------------------------
# Persistencia.
# ---------------------------------------------------------------------------
def _load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_config(cfg: dict) -> None:
    with _write_lock:
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = CONFIG_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False),
                           encoding="utf-8")
            os.replace(tmp, CONFIG_PATH)
        except Exception as e:
            _LOG.warning(f"No se pudo guardar config: {e}")


# ---------------------------------------------------------------------------
# Detección.
# ---------------------------------------------------------------------------
def _has_secret(secret_name: str) -> bool:
    """True si el secreto está configurado y no vacío."""
    if not secret_name:
        return False
    try:
        from core.config_registry import get_registry
        v = get_registry().get_secret(secret_name)
        if v:
            return True
    except Exception:
        pass
    # Fallback: leer config directo.
    cfg = _load_config()
    return bool(str(cfg.get(secret_name) or "").strip())


def _has_endpoint(cfg_keys: tuple[str, ...]) -> bool:
    """True si alguno de los keys de config indica un endpoint activo."""
    cfg = _load_config()
    for k in cfg_keys:
        section = cfg.get(k)
        if isinstance(section, dict):
            if section.get("enabled"):
                url = section.get("url") or section.get("base_url")
                if url:
                    return True
        elif isinstance(section, list):
            for entry in section:
                if isinstance(entry, dict) and entry.get("enabled"):
                    url = entry.get("base_url")
                    if url:
                        return True
    return False


def _probe_ollama() -> bool:
    """True si Ollama responde en localhost:11434."""
    try:
        req = urllib.request.Request(
            "http://localhost:11434/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=2):
            return True
    except Exception:
        return False


def detect_providers() -> list[dict]:
    """Devuelve la lista completa de providers con su estado de disponibilidad.

    Returns:
        Lista de dicts: {"id", "display", "available", "reason",
        "is_local", "free_tier", "hint"}.
        El orden es el de PROVIDERS.
    """
    cfg = _load_config()
    out: list[dict] = []
    for p in PROVIDERS:
        entry = {
            "id": p["id"],
            "display": p["display"],
            "is_local": p["is_local"],
            "free_tier": p["free_tier"],
            "hint": p["hint"],
            "available": False,
            "reason": "",
        }

        if p["secret"]:
            if _has_secret(p["secret"]):
                entry["available"] = True
                entry["reason"] = f"API key '{p['secret']}' configurada"
            else:
                entry["reason"] = f"Falta '{p['secret']}'"
        elif p["id"] == "ollama":
            if _probe_ollama():
                entry["available"] = True
                entry["reason"] = "Ollama responde en localhost:11434"
            else:
                entry["reason"] = "Ollama no responde en localhost:11434"
        elif "endpoint_keys" in p:
            if _has_endpoint(p["endpoint_keys"]):
                entry["available"] = True
                entry["reason"] = (
                    f"Endpoint configurado en {p['endpoint_keys']}")
            else:
                entry["reason"] = (
                    f"Ningún endpoint configurado en {p['endpoint_keys']}")
        else:
            entry["reason"] = "Configuración desconocida"

        if "alias_of" in p:
            entry["alias_of"] = p["alias_of"]

        out.append(entry)
    return out


def is_wizard_done() -> bool:
    """True si el usuario ya completó el wizard alguna vez."""
    cfg = _load_config()
    wiz = cfg.get("provider_wizard") or {}
    return bool(wiz.get("done"))


def mark_wizard_done(provider_id: str | None = None) -> None:
    """Marca el wizard como hecho y opcionalmente guarda la elección."""
    cfg = _load_config()
    wiz = cfg.setdefault("provider_wizard", {})
    wiz["done"] = True
    if provider_id:
        # Merge in-place en lugar de invocar choose_provider (que crea un
        # dict nuevo con persist=False y no lo devuelve).
        if provider_id not in PROVIDER_TO_DEFAULT_MODEL:
            _LOG.warning(f"provider_id desconocido: {provider_id}")
        else:
            default_model = PROVIDER_TO_DEFAULT_MODEL[provider_id]
            wiz["chosen"] = provider_id
            wiz["chosen_model"] = default_model
            wiz["chosen_at"] = _now_iso()
            cfg["default_ai_model"] = default_model
    _save_config(cfg)


def choose_provider(provider_id: str, persist: bool = True) -> bool:
    """Elige un provider como default_ai_model. Persiste en ambos
    cyra_config.json Y api_keys.json (porque core.ai_router._get_config
    los mezcla con update y el último gana; api_keys.json queda como
    legado de la versión anterior del codebase).

    Args:
        provider_id: uno de los IDs en PROVIDERS (gemini, openrouter, etc).
        persist: si True, escribe a disco; si False, sólo en memoria.

    Returns:
        True si la elección fue válida.
    """
    if provider_id not in PROVIDER_TO_DEFAULT_MODEL:
        _LOG.warning(f"provider_id desconocido: {provider_id}")
        return False
    default_model = PROVIDER_TO_DEFAULT_MODEL[provider_id]
    if not persist:
        return True

    # 1) Actualizar cyra_config.json (canal principal del Sprint 5+).
    cfg = _load_config()
    wiz = cfg.setdefault("provider_wizard", {})
    wiz["chosen"] = provider_id
    wiz["chosen_model"] = default_model
    wiz["chosen_at"] = _now_iso()
    cfg["default_ai_model"] = default_model
    _save_config(cfg)

    # 2) También actualizar api_keys.json para compatibilidad con
    # core.ai_router._get_config (mezcla ambos con update; el último gana).
    api_keys_path = BASE_DIR / "config" / "api_keys.json"
    if api_keys_path.exists():
        try:
            api_cfg = json.loads(api_keys_path.read_text(encoding="utf-8"))
            api_cfg["default_ai_model"] = default_model
            tmp = api_keys_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(api_cfg, indent=2, ensure_ascii=False),
                           encoding="utf-8")
            import os as _os
            _os.replace(tmp, api_keys_path)
        except Exception as e:
            _LOG.warning(f"No se pudo actualizar api_keys.json: {e}")

    _LOG.info(f"provider elegido: {provider_id} (default_ai_model={default_model})")
    return True


def get_chosen() -> dict | None:
    """Devuelve la elección persistida del wizard, o None si no hay.

    Returns:
        {"provider": str, "model": str, "at": str} o None.
    """
    cfg = _load_config()
    wiz = cfg.get("provider_wizard") or {}
    if not wiz.get("chosen"):
        return None
    return {
        "provider": wiz.get("chosen"),
        "model": wiz.get("chosen_model"),
        "at": wiz.get("chosen_at"),
    }


def _now_iso() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Auto-selección (para main.py cuando el wizard no se ejecutó manualmente).
# ---------------------------------------------------------------------------
def auto_pick_if_needed() -> str | None:
    """Si el wizard no se ejecutó, elige automáticamente el primer provider
    disponible y lo marca como hecho.

    Returns:
        provider_id elegido, o None si no hay providers disponibles.
    """
    if is_wizard_done():
        return get_chosen()["provider"] if get_chosen() else None
    available = detect_providers()
    available_ids = [p["id"] for p in available if p["available"]]
    if not available_ids:
        return None
    chosen = available_ids[0]
    _LOG.info(
        f"Wizard no ejecutado; auto-eligiendo '{chosen}' "
        f"(primer provider disponible de {len(available_ids)})")
    mark_wizard_done(chosen)
    return chosen


__all__ = [
    "PROVIDERS",
    "PROVIDER_TO_DEFAULT_MODEL",
    "detect_providers",
    "is_wizard_done",
    "mark_wizard_done",
    "choose_provider",
    "get_chosen",
    "auto_pick_if_needed",
]
