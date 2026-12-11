# -*- coding: utf-8 -*-
"""
ollama_coder_agent.py — Agente Programador local con Ollama.

Modelo por defecto: qwen3-coder:latest
Especializado en:
  - Generación de código Python, JavaScript, SQL y otros lenguajes
  - Revisión, corrección y optimización de código existente
  - Explicación de algoritmos y estructuras
  - Debugging y propuesta de soluciones técnicas
  - Creación de scripts de automatización
"""
from __future__ import annotations

from pathlib import Path
import sys
import json

_BASE = Path(__file__).resolve().parent.parent
if str(_BASE) not in sys.path:
    sys.path.insert(0, str(_BASE))

from core.ollama_client import query_ollama, check_ollama_status, get_ollama_config


_DEFAULT_SYSTEM = (
    "Eres un Agente Programador experto de CYRA. "
    "Respondes SIEMPRE en español con código limpio, comentado y funcional. "
    "Cuando generes código:\n"
    "  1. Usa bloques de código con el lenguaje indicado (```python, ```javascript, etc.).\n"
    "  2. Incluye comentarios explicativos en líneas clave.\n"
    "  3. Si hay errores en el código del usuario, explica QUÉ falló y CÓMO lo corregiste.\n"
    "  4. Propone mejoras o variantes cuando sea relevante.\n"
    "Prioriza código portable, seguro y bien estructurado."
)


def ollama_coder_agent(parameters: dict, player=None) -> str:
    """
    Herramienta CYRA: delega tareas de programación al modelo Ollama Coder local.

    Parámetros esperados:
        prompt (str): La tarea de programación, código a revisar o pregunta técnica.
        language (str, opcional): Lenguaje de programación objetivo (python, js, sql...).
        system_prompt (str, opcional): Prompt de sistema personalizado.
        temperature (float, opcional): Creatividad (0.0–0.5 recomendado para código).
        timeout (int, opcional): Tiempo máximo en segundos (default 240 para modelos grandes).
    """
    prompt = parameters.get("prompt", "").strip()
    if not prompt:
        return "Error: El parámetro 'prompt' no puede estar vacío."

    language     = parameters.get("language", "").strip()
    temperature  = float(parameters.get("temperature", 0.2))   # Baja temperatura → código más preciso
    timeout      = int(parameters.get("timeout", 240))

    # Construir system prompt con el lenguaje si fue especificado
    if language:
        system_prompt = (
            f"Eres un Agente Programador experto en {language.upper()} de CYRA.\n"
            + _DEFAULT_SYSTEM.split("Eres un Agente Programador experto de CYRA.\n")[-1]
        )
    else:
        system_prompt = parameters.get("system_prompt", _DEFAULT_SYSTEM)

    # Verificar disponibilidad de Ollama
    status = check_ollama_status()
    if status["status"] != "online":
        return (
            f"⚠️ Ollama no está disponible ({status.get('error', 'sin detalles')}).\n"
            "Asegúrese de que el servicio Ollama esté corriendo en http://localhost:11434."
        )

    # Verificar que el modelo coder esté instalado
    cfg = get_ollama_config()
    coder_model = cfg.get("ollama_model_coder", "qwen3-coder:latest")
    installed   = status.get("models", [])

    model_to_use = None
    for m in installed:
        if coder_model.split(":")[0] in m:
            model_to_use = m
            break

    if not model_to_use:
        # Fallback: intentar con el modelo cognitivo si el coder no está
        fallback_note = (
            f"\n⚠️ Modelo coder '{coder_model}' no encontrado. Usando modelo cognitivo de fallback."
        )
        model_to_use = cfg.get("ollama_model_cognitive")
    else:
        fallback_note = ""

    if player:
        try:
            player.write_log(f"💻 Agente Coder Ollama ({model_to_use}) procesando...")
        except Exception:
            pass

    result = query_ollama(
        prompt=prompt,
        model=model_to_use,
        system_prompt=system_prompt,
        temperature=temperature,
        timeout=timeout,
    )

    return result + fallback_note if fallback_note else result
