# -*- coding: utf-8 -*-
"""
core/voice_service.py — Servicio de voz (TTS y STT) para CYRA.

Maneja la selección de voces, síntesis de voz (Text-to-Speech)
y resolución del modelo Vosk para reconocimiento offline.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Optional

from core.logger import get_logger

log = get_logger("cyra.voice_service")

_ROOT = Path(__file__).resolve().parent.parent


def get_cyra_voice() -> str:
    """
    Obtiene el nombre de la voz configurada para CYRA.
    """
    cfg_file = _ROOT / "config" / "cyra_config.json"
    if cfg_file.exists():
        try:
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            voice = cfg.get("cyra_voice") or cfg.get("voice_name")
            if voice:
                return voice
        except Exception as err:
            log.error("Error leyendo voz desde configuración: %s", err)

    return "Kore"  # Voz oficial de CYRA


def get_vosk_model_path() -> Optional[Path]:
    """
    Retorna la ruta hacia el modelo Vosk para STT offline si existe.
    """
    candidates = [
        _ROOT / "config" / "vosk_model",
        _ROOT / "models" / "vosk_model",
        _ROOT / "vosk_model",
    ]

    for p in candidates:
        if p.exists() and p.is_dir():
            log.info("Modelo Vosk encontrado en: %s", p)
            return p

    log.info("No se encontró el modelo Vosk para reconocimiento offline.")
    return None
