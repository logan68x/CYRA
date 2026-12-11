"""Configuración de Voz KORE CYRA - Síntesis de Voz Personalizada.

Responsabilidades:
- Configurar síntesis de voz con identidad KORE
- Gestionar idioma español latino
- Configurar tono sarcástico configurable (0-5)
- Almacenar parámetros de voz preferidos

Configuración almacenada en: <Vault>/CYRA_Agents/Voice/kore_voice_config.json
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional


def _NOW() -> str:
    """Devuelve la hora actual en formato ISO."""
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _get_vault_dir() -> Path:
    """Obtener directorio del Vault de Obsidian."""
    try:
        from actions.obsidian_brain import get_vault_dir
        return Path(str(get_vault_dir()))
    except Exception:
        return Path.home() / "ObsidianVault"


def _voice_dir() -> Path:
    """Directorio para configuración de voz KORE."""
    path = _get_vault_dir() / "CYRA_Agents" / "Voice"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _voice_config_file() -> Path:
    return _voice_dir() / "kore_voice_config.json"


DEFAULT_VOICE_CONFIG: Dict[str, Any] = {
    "voice_identity": "KORE",
    "language": "es-419",
    "region": "argentina",
    "sarcasm_level": 4,
    "voice_gender": "neutral",
    "speech_rate": 1.0,
    "pitch": 1.0,
    "volume": 1.0,
    "fallback_to_system": True,
    "last_updated": "",
}

_voice_config: Optional[Dict[str, Any]] = None


def load_config() -> Dict[str, Any]:
    """Cargar o crear la configuración de voz KORE."""
    global _voice_config
    if _voice_config is not None:
        return _voice_config

    config_path = _voice_config_file()
    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                _voice_config = json.load(f)
            for key, value in DEFAULT_VOICE_CONFIG.items():
                if key not in _voice_config:
                    _voice_config[key] = value
            return _voice_config
        except Exception:
            pass

    _voice_config = DEFAULT_VOICE_CONFIG.copy()
    _voice_config["last_updated"] = _NOW()
    save_config()
    return _voice_config


def save_config() -> bool:
    """Guardar configuración de voz actual."""
    global _voice_config
    if _voice_config is None:
        return False
    config_path = _voice_config_file()
    try:
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(_voice_config, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def set_sarcasm_level(level: int) -> bool:
    """Establecer nivel de sarcasmo (0-5)."""
    config = load_config()
    if 0 <= level <= 5:
        config["sarcasm_level"] = level
        config["last_updated"] = _NOW()
        return save_config()
    return False


def get_sarcasm_level() -> int:
    """Obtener nivel actual de sarcasmo."""
    return load_config().get("sarcasm_level", 0)


def set_language(language: str) -> bool:
    """Establecer idioma de síntesis de voz."""
    config = load_config()
    valid_languages = [
        "es-419", "es-ES", "es-MX", "es-AR", "es-CL", "es-CO",
        "es-PA", "es-PY", "es-UY", "es-VE", "en-US", "en-GB",
    ]
    if language in valid_languages:
        config["language"] = language
        config["last_updated"] = _NOW()
        return save_config()
    return False


def get_language() -> str:
    """Obtener idioma actual de síntesis."""
    return load_config().get("language", "es-419")


def set_voice_identity(identity: str) -> bool:
    """Establecer identidad de voz."""
    config = load_config()
    valid_identities = ["KORE", "Kore", "Aoede", "Charon", "Fenrir", "Leda", "Orus", "Puck", "Zephyr"]
    if identity in valid_identities:
        config["voice_identity"] = identity
        config["last_updated"] = _NOW()
        return save_config()
    return False


def get_voice_identity() -> str:
    """Obtener identidad de voz actual."""
    return load_config().get("voice_identity", "KORE")


def get_full_config() -> Dict[str, Any]:
    """Obtener configuración completa de voz."""
    return load_config()
