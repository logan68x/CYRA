# -*- coding: utf-8 -*-
"""
core/ai_engine.py — Gestor de Inteligencia Artificial para CYRA.

Maneja la carga del prompt del sistema, configuración de modelos Gemini,
y formateo de instrucciones context-aware.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Optional

from core.logger import get_logger

log = get_logger("cyra.ai_engine")

_ROOT = Path(__file__).resolve().parent.parent


def load_system_prompt() -> str:
    """
    Carga el prompt del sistema desde la carpeta config o prompt.txt.
    """
    prompt_paths = [
        _ROOT / "config" / "system_prompt.txt",
        _ROOT / "core" / "prompt.txt",
        _ROOT / "prompt.txt",
    ]

    base_prompt = ""
    for p in prompt_paths:
        if p.exists():
            try:
                content = p.read_text(encoding="utf-8").strip()
                if content:
                    log.info("Prompt del sistema cargado desde '%s'", p.name)
                    base_prompt = content
                    break
            except Exception as err:
                log.error("Error leyendo '%s': %s", p, err)

    if not base_prompt:
        log.warning("No se encontró prompt personalizado. Usando prompt por defecto de CYRA.")
        base_prompt = (
            "Eres CYRA, una asistente de inteligencia artificial avanzada para escritorio. "
            "Eres eficiente, respetuosa, precisa y hablas en español neutro o argentino profesional."
        )

    try:
        from core.personality_manager import get_personality_prompt
        pers_prompt = get_personality_prompt()
        if pers_prompt:
            base_prompt = f"{base_prompt}\n\n{pers_prompt}"
    except Exception as err:
        log.debug("No se pudo inyectar perfil de personalidad: %s", err)

    return base_prompt


def get_api_key() -> str:
    """
    Obtiene la API key de Gemini desde la configuración o las variables de entorno.
    """
    import os

    # 1. Variable de entorno
    env_key = os.getenv("GEMINI_API_KEY")
    if env_key:
        return env_key

    # 2. Configuración JSON
    cfg_file = _ROOT / "config" / "cyra_config.json"
    if cfg_file.exists():
        try:
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            key = cfg.get("gemini_api_key") or cfg.get("api_key")
            if key:
                return key
        except Exception as err:
            log.error("Error leyendo API key desde config: %s", err)

    log.warning("No se encontró la API Key de Gemini.")
    return ""
