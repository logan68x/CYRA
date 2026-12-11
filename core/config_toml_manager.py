# -*- coding: utf-8 -*-
"""
config_toml_manager.py — Gestor de configuración en formato TOML para CYRA.
Permite vincular modelos locales (Ollama, Llama.cpp, LM Studio) y externos ajenos a OpenAI.
Mantiene compatibilidad con la estructura ~/.codex/config.toml
"""

import os
import json
from pathlib import Path

USER_HOME = Path.home()
CODEX_DIR = USER_HOME / ".codex"
CONFIG_TOML_PATH = CODEX_DIR / "config.toml"
LOCAL_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "config.toml"

DEFAULT_CONFIG_DATA = {
    "model": "aratan/qwen3.7-abliterated-35b-q4:latest",
    "provider": "Ollama",
    "agents": {
        "cyra": {
            "name": "CYRA Core",
            "role": "Coordinadora General de Inteligencia Artificial",
            "provider": "Ollama",
            "model": "aratan/qwen3.7-abliterated-35b-q4:latest",
            "prompt": "Eres CYRA, la IA central y coordinadora de la oficina virtual."
        },
        "adam": {
            "name": "Adam",
            "role": "Experto en Marketing, Branding y Redacción",
            "provider": "Ollama",
            "model": "qwen3:8b",
            "prompt": "Eres Adam, experto en estrategias de marketing, comunicación digital y redacción de eslóganes."
        },
        "bog": {
            "name": "Bog",
            "role": "Especialista en Ciberseguridad y Auditoría",
            "provider": "Llama-CPP",
            "model": "llama3.2:3b",
            "prompt": "Eres Bog, especialista en seguridad informática, análisis de riesgos y listas de verificación de ciberseguridad."
        },
        "hermes": {
            "name": "Hermes",
            "role": "Gestor de Automatizaciones y Datos Externalizados",
            "provider": "Ollama",
            "model": "qwen3-coder:latest",
            "prompt": "Eres Hermes, encargado de conectar APIs, procesar flujos de trabajo e integraciones."
        }
    },
    "model_providers": [
        {
            "name": "Ollama",
            "url": "http://localhost:11434",
            "api_key": "",
            "format": "openai"
        },
        {
            "name": "Llama-CPP",
            "url": "http://localhost:8080",
            "api_key": "",
            "format": "openai"
        },
        {
            "name": "LM-Studio",
            "url": "http://localhost:1234",
            "api_key": "",
            "format": "openai"
        }
    ]
}


def _ensure_dir_exists():
    """Garantiza que la carpeta .codex exista."""
    try:
        CODEX_DIR.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        print(f"[config_toml_manager] Error al crear carpeta .codex: {e}")


def dump_toml_string(data: dict) -> str:
    """Genera una representación TOML limpia sin requerir bibliotecas externas."""
    lines = []
    lines.append(f'# Configuración de Modelos y Agentes CYRA / Codex')
    lines.append(f'model = "{data.get("model", "")}"')
    lines.append(f'provider = "{data.get("provider", "")}"')
    lines.append("")

    # Agentes
    agents = data.get("agents", {})
    for agent_id, agent_info in agents.items():
        lines.append(f'[agents.{agent_id}]')
        lines.append(f'name = "{agent_info.get("name", agent_id)}"')
        lines.append(f'role = "{agent_info.get("role", "")}"')
        lines.append(f'provider = "{agent_info.get("provider", "")}"')
        lines.append(f'model = "{agent_info.get("model", "")}"')
        # escapado de comillas en prompts
        clean_prompt = agent_info.get("prompt", "").replace('"', '\\"')
        lines.append(f'prompt = "{clean_prompt}"')
        lines.append("")

    # Model providers
    providers = data.get("model_providers", [])
    for prov in providers:
        lines.append("[[model_providers]]")
        lines.append(f'name = "{prov.get("name", "")}"')
        lines.append(f'url = "{prov.get("url", "")}"')
        lines.append(f'api_key = "{prov.get("api_key", "")}"')
        lines.append(f'format = "{prov.get("format", "openai")}"')
        lines.append("")

    return "\n".join(lines)


def load_config_toml() -> dict:
    """Carga config.toml desde ~/.codex/config.toml o fallback local."""
    target = CONFIG_TOML_PATH if CONFIG_TOML_PATH.exists() else LOCAL_CONFIG_PATH
    if not target.exists():
        save_config_toml(DEFAULT_CONFIG_DATA)
        return DEFAULT_CONFIG_DATA

    try:
        # Intentar con tomllib en Python 3.11+
        import tomllib
        with open(target, "rb") as f:
            parsed = tomllib.load(f)
            # Combinar con los valores por defecto si faltan claves
            res = dict(DEFAULT_CONFIG_DATA)
            res.update(parsed)
            return res
    except Exception:
        # Si no hay tomllib o el archivo está vacío, usar defaults
        return DEFAULT_CONFIG_DATA


def save_config_toml(data: dict) -> bool:
    """Guarda la configuración en ~/.codex/config.toml y en el directorio local de CYRA."""
    _ensure_dir_exists()
    content = dump_toml_string(data)
    
    success = True
    try:
        CONFIG_TOML_PATH.write_text(content, encoding="utf-8")
    except Exception as e:
        print(f"[config_toml_manager] Error guardando en {CONFIG_TOML_PATH}: {e}")
        success = False

    try:
        LOCAL_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        LOCAL_CONFIG_PATH.write_text(content, encoding="utf-8")
    except Exception as e:
        print(f"[config_toml_manager] Error guardando en {LOCAL_CONFIG_PATH}: {e}")

    return success
