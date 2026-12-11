# -*- coding: utf-8 -*-
"""
ollama_queencoder_tool.py — Herramienta legada QueenCoder para Ollama.
Refactorizada en v2.0 para usar core.ollama_client en lugar de requests directo.
"""
from __future__ import annotations

from pathlib import Path
import sys

_BASE = Path(__file__).resolve().parent.parent
if str(_BASE) not in sys.path:
    sys.path.insert(0, str(_BASE))

from core.ollama_client import query_ollama


def query_ollama_queencoder(prompt: str, temperature: float = 0.7) -> str:
    """
    Envía un prompt al modelo QueenCoder en Ollama local.
    Usa el cliente unificado de core.ollama_client.
    """
    return query_ollama(
        prompt=prompt,
        model="queencoder",
        temperature=temperature,
        timeout=120,
    )


def ollama_queencoder_tool(parameters: dict, player=None) -> str:
    prompt      = parameters.get("prompt")
    temperature = parameters.get("temperature", 0.7)
    if not prompt:
        return "Error: El prompt no puede estar vacío."
    return query_ollama_queencoder(prompt, temperature)