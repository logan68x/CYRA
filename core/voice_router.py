"""Catálogo y política de selección de voz de CYRA.

La fuente editable de prioridades es el Vault Obsidian. Este módulo nunca intenta
extraer cookies o tokens de ChatGPT: una sesión web no autoriza el uso de la API.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any


BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
VOICE_POLICY_PATH = BASE_DIR / "ARCHITECTURE" / "Mind" / "08 - Voice Priorities.md"

DEFAULT_POLICY: dict[str, Any] = {
    "mode": "auto",
    "provider_priority": ["gemini", "openai", "edge", "system"],
    "default_voice": {
        "gemini": "Kore",
        "openai": "marin",
        "edge": "es-MX-DaliaNeural",
        "system": "default",
    },
}

OPENAI_VOICES = [
    ("marin", "Marin", "Natural y expresiva"),
    ("cedar", "Cedar", "Cálida y equilibrada"),
    ("coral", "Coral", "Clara y conversacional"),
    ("nova", "Nova", "Dinámica"),
    ("alloy", "Alloy", "Neutral"),
    ("onyx", "Onyx", "Grave"),
    ("shimmer", "Shimmer", "Suave"),
]

GEMINI_VOICES = [
    ("Kore", "Kore", "Voz oficial de CYRA — Suave, precisa y cálida en español latino"),
    ("Aoede", "Aoede", "Cálida y sofisticada"),
    ("Leda", "Leda", "Natural y fluida"),
    ("Zephyr", "Zephyr", "Dinámica y expresiva"),
    ("Charon", "Charon", "Profunda y seria"),
    ("Puck", "Puck", "Ágil y versátil"),
    ("Fenrir", "Fenrir", "Grave y autoritaria"),
    ("Orus", "Orus", "Clásica y equilibrada"),
]

EDGE_VOICES = [
    ("es-AR-ElenaNeural", "Elena (Argentina)", "Natural, español rioplatense"),
    ("es-AR-TomasNeural", "Tomás (Argentina)", "Grave, español rioplatense"),
    ("es-MX-DaliaNeural", "Dalia (México)", "Cálida"),
    ("es-MX-JorgeNeural", "Jorge (México)", "Profunda"),
    ("es-ES-ElviraNeural", "Elvira (España)", "Suave"),
    ("es-ES-AlvaroNeural", "Álvaro (España)", "Ágil"),
]


def load_voice_policy(path: Path | None = None) -> dict[str, Any]:
    """Carga el bloque JSON `cyra-voice-policy` del Vault, con fallback seguro."""
    policy = json.loads(json.dumps(DEFAULT_POLICY))
    source = path or VOICE_POLICY_PATH
    try:
        text = source.read_text(encoding="utf-8")
        match = re.search(r"```cyra-voice-policy\s*(\{.*?\})\s*```", text, re.DOTALL)
        if match:
            custom = json.loads(match.group(1))
            if isinstance(custom.get("provider_priority"), list):
                allowed = {"openai", "gemini", "edge", "system"}
                ordered = [str(x) for x in custom["provider_priority"] if str(x) in allowed]
                if ordered:
                    policy["provider_priority"] = ordered
            if isinstance(custom.get("default_voice"), dict):
                policy["default_voice"].update(custom["default_voice"])
            if custom.get("mode") in {"auto", "manual"}:
                policy["mode"] = custom["mode"]
    except Exception:
        pass
    return policy


def load_voice_config() -> dict[str, Any]:
    """Runtime preferences and resolved credentials; never return this to JS."""
    cfg = {}
    for name in ("cyra_config.json", "api_keys.json"):
        try:
            data = json.loads((BASE_DIR / "config" / name).read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
        except (OSError, ValueError):
            pass
    try:
        from core.config_registry import get_registry
        registry = get_registry()
        for key in ("gemini_api_key", "openai_api_key"):
            resolved = registry.get_secret(key)
            if resolved:
                cfg[key] = resolved
    except Exception:
        pass
    for key in ("gemini_api_key", "openai_api_key"):
        if str(cfg.get(key) or "").startswith("ENV:"):
            cfg[key] = ""
    if str(cfg.get("CYRA_voice") or cfg.get("cyra_voice") or "").casefold() == "kore":
        cfg.pop("CYRA_voice", None)
        cfg["cyra_voice"] = "Kore"
    return cfg


def provider_availability(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Detecta proveedores utilizables sin enviar credenciales ni consumir cuota."""
    openai_key = str(config.get("openai_api_key") or "").strip()
    gemini_key = str(config.get("gemini_api_key") or "").strip()
    return {
        "openai": {
            "available": bool(openai_key),
            "reason": "API key configurada" if openai_key else "Requiere OpenAI API key",
        },
        "gemini": {
            "available": bool(gemini_key),
            "reason": "API key configurada" if gemini_key else "Requiere Gemini API key",
        },
        "edge": {
            "available": importlib.util.find_spec("edge_tts") is not None,
            "reason": "Disponible en este equipo" if importlib.util.find_spec("edge_tts") else "edge-tts no está instalado",
        },
        "system": {"available": True, "reason": "Fallback del sistema"},
    }


def resolve_voice(config: dict[str, Any]) -> dict[str, str]:
    """Resuelve proveedor/voz respetando selección manual y prioridades del Vault."""
    policy = load_voice_policy()
    availability = provider_availability(config)
    selected_provider = str(config.get("voice_provider") or "auto")
    selected_voice = str(config.get("CYRA_voice") or config.get("cyra_voice") or "")

    if selected_provider == "gemini" and selected_voice.casefold() == "kore":
        return {"provider": "gemini", "voice": "Kore", "selection": selected_provider}

    if selected_provider != "auto" and availability.get(selected_provider, {}).get("available"):
        provider = selected_provider
    else:
        provider = next(
            (p for p in policy["provider_priority"] if availability.get(p, {}).get("available")),
            "system",
        )

    if selected_provider == provider and selected_voice:
        voice = selected_voice
    else:
        voice = str(policy["default_voice"].get(provider) or "default")
    return {"provider": provider, "voice": voice, "selection": selected_provider}


def get_voice_catalog(config: dict[str, Any]) -> dict[str, Any]:
    policy = load_voice_policy()
    availability = provider_availability(config)
    resolved = resolve_voice(config)
    definitions = {
        "openai": ("OpenAI", OPENAI_VOICES),
        "gemini": ("Gemini", GEMINI_VOICES),
        "edge": ("Edge TTS", EDGE_VOICES),
        "system": ("Sistema", [("default", "Predeterminada", "Voz instalada en Windows")]),
    }
    providers = []
    provider_ids = list(dict.fromkeys(policy["provider_priority"] + list(definitions)))
    for rank, provider_id in enumerate(provider_ids, start=1):
        label, voices = definitions[provider_id]
        providers.append({
            "id": provider_id,
            "name": label,
            "priority": rank,
            **availability[provider_id],
            "voices": [
                {"id": voice_id, "name": name, "description": description}
                for voice_id, name, description in voices
            ],
        })
    return {
        "ok": True,
        "mode": str(config.get("voice_provider") or "auto"),
        "resolved": resolved,
        "providers": providers,
        "chatgpt_session": {
            "detected": False,
            "usable_for_api": False,
            "reason": "La sesión de ChatGPT no es una credencial de OpenAI API.",
        },
        "policy_source": str(VOICE_POLICY_PATH),
    }
