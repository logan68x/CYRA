# -*- coding: utf-8 -*-
"""
ollama_cognitive_agent.py — Agente Cognitivo local con Ollama.

Modelo por defecto: aratan/qwen3.7-abliterated-35b-q4:latest
Especializado en:
  - Análisis y síntesis de textos largos
  - Redacción de documentos, informes, correos
  - Respuestas conversacionales avanzadas con IA 100% local
  - Procesamiento de datos sensibles sin enviarlos a la nube
"""
from __future__ import annotations

from pathlib import Path
import sys

# Asegurar que el directorio raíz esté en el path
_BASE = Path(__file__).resolve().parent.parent
if str(_BASE) not in sys.path:
    sys.path.insert(0, str(_BASE))

from core.ollama_client import query_ollama, check_ollama_status


# Prompt de sistema por defecto para el agente cognitivo
_DEFAULT_SYSTEM = (
    "Eres un Agente Cognitivo especializado de CYRA. "
    "Respondes en español de forma clara, analítica y detallada. "
    "Tu rol es analizar textos, redactar documentos, sintetizar información compleja "
    "y proporcionar respuestas intelectualmente ricas. "
    "Siempre fundamenta tus respuestas con razonamiento sólido."
)


def ollama_cognitive_agent(parameters: dict, player=None) -> str:
    """
    Herramienta CYRA: delega una tarea cognitiva al modelo Ollama local.

    Parámetros esperados:
        prompt (str): La consulta, texto a analizar o instrucción de redacción.
        system_prompt (str, opcional): Prompt de sistema personalizado.
        temperature (float, opcional): Creatividad del modelo (0.0–1.0, default 0.7).
        timeout (int, opcional): Tiempo máximo de espera en segundos (default 180).
    """
    prompt = parameters.get("prompt", "").strip()
    if not prompt:
        return "Error: El parámetro 'prompt' no puede estar vacío."

    system_prompt = parameters.get("system_prompt", _DEFAULT_SYSTEM)
    temperature   = float(parameters.get("temperature", 0.7))
    timeout       = int(parameters.get("timeout", 180))

    # Verificar que Ollama esté activo antes de intentar la consulta
    status = check_ollama_status()
    if status["status"] != "online":
        return (
            f"⚠️ Ollama no está disponible en este momento ({status.get('error', 'sin detalles')}).\n"
            "Asegúrese de que el servicio Ollama esté corriendo en http://localhost:11434."
        )

    if player:
        try:
            player.write_log("🧠 Agente Cognitivo Ollama procesando...")
        except Exception:
            pass

    result = query_ollama(
        prompt=prompt,
        system_prompt=system_prompt,
        temperature=temperature,
        timeout=timeout,
        # Usar el modelo cognitivo configurado (aratan/qwen3.7-abliterated-35b-q4)
        model=None  # None → usa ollama_model_cognitive de api_keys.json
    )

    return result
