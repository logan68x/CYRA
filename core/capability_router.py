"""Independent routing for vision, research, browser and messaging capabilities."""
from __future__ import annotations

import json
import urllib.request
from copy import deepcopy
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "capability_routing.json"


def load_capability_config() -> dict[str, Any]:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_capability_config(changes: dict[str, Any]) -> dict[str, Any]:
    """Merge validated capability settings without touching voice configuration."""
    current = load_capability_config()
    clean = deepcopy(changes) if isinstance(changes, dict) else {}
    clean.pop("voice_provider", None)
    if isinstance(clean.get("voice"), dict):
        clean["voice"] = {
            "independent": True,
            "uses_existing_voice_settings": True,
        }
    _deep_merge(current, clean)
    current.setdefault("voice", {})["independent"] = True
    current["voice"]["uses_existing_voice_settings"] = True
    CONFIG_FILE.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "config": current}


def _deep_merge(target: dict, source: dict) -> None:
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_merge(target[key], value)
        else:
            target[key] = value


def _probe(url: str, endpoint: str, timeout: float = 1.5) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(url.rstrip("/") + endpoint, timeout=timeout) as response:
            return {"online": response.status == 200, "status": response.status}
    except Exception as exc:
        return {"online": False, "error": str(exc)}


def capability_status() -> dict[str, Any]:
    cfg = load_capability_config()
    vision = cfg.get("vision", {})
    router = cfg.get("model_router", {})
    omni = router.get("omniroute", {})
    hermes = router.get("hermes", {})
    omni_status = _probe(str(omni.get("url") or "http://localhost:20128"), "/v1/models")
    try:
        from core.omniroute_auth import get_omniroute_token
        omni_status["authenticated"] = bool(omni.get("api_key") or get_omniroute_token())
    except Exception:
        omni_status["authenticated"] = bool(omni.get("api_key"))
    try:
        from core.harness_bridge import harness_status
        harness = harness_status()
    except Exception as exc:
        harness = {"ok": False, "error": str(exc)}
    return {
        "ok": True,
        "voice_independent": True,
        "ollama": _probe(str(vision.get("ollama_url") or "http://localhost:11434"), "/api/tags"),
        "omniroute": omni_status,
        "hermes": _probe(str(hermes.get("url") or "http://127.0.0.1:9119"), "/api/status"),
        "harness": harness,
        "config": cfg,
    }
