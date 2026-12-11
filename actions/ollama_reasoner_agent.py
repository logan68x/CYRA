# -*- coding: utf-8 -*-
"""
ollama_reasoner_agent.py — Agente de Razonamiento Profundo local con Ollama.

Modelo por defecto: ornith:35b
Especializado en:
  - Análisis lógico y filosófico paso a paso
  - Resolución de problemas complejos con cadena de pensamiento
  - Investigación y síntesis de temas multifacéticos
  - Evaluación de decisiones con pros/contras y razonamiento estructurado
  - Detección de falacias, inconsistencias y sesgos
"""
from __future__ import annotations

from pathlib import Path
import sys

_BASE = Path(__file__).resolve().parent.parent
if str(_BASE) not in sys.path:
    sys.path.insert(0, str(_BASE))

from core.ollama_client import query_ollama, check_ollama_status, get_ollama_config


_DEFAULT_SYSTEM = (
    "Eres el Agente de Razonamiento Profundo de CYRA. "
    "Tu rol es analizar problemas complejos con máxima rigurosidad intelectual. "
    "SIEMPRE estructuras tu respuesta en pasos claros:\n"
    "  1. **Comprensión del problema**: Reformula el problema con tus propias palabras.\n"
    "  2. **Análisis**: Desglosa los factores, variables y relaciones clave.\n"
    "  3. **Razonamiento**: Aplica lógica deductiva/inductiva, considera múltiples perspectivas.\n"
    "  4. **Conclusión**: Sintetiza tu análisis en una respuesta fundamentada.\n"
    "  5. **Advertencias**: Señala limitaciones, incertidumbres o aspectos no resueltos.\n"
    "Responde siempre en español con profundidad y claridad académica."
)


def ollama_reasoner_agent(parameters: dict, player=None) -> str:
    """
    Herramienta CYRA: delega un problema de razonamiento complejo al modelo Ollama Reasoner.

    Parámetros esperados:
        prompt (str): El problema, dilema o pregunta compleja a analizar.
        depth (str, opcional): 'shallow' (rápido) o 'deep' (exhaustivo, default).
        system_prompt (str, opcional): Prompt de sistema personalizado.
        temperature (float, opcional): Creatividad (0.5–0.9 recomendado para razonamiento).
        timeout (int, opcional): Tiempo máximo en segundos (default 300 para modelos grandes).
    """
    prompt = parameters.get("prompt", "").strip()
    if not prompt:
        return "Error: El parámetro 'prompt' no puede estar vacío."

    depth        = parameters.get("depth", "deep").lower()
    temperature  = float(parameters.get("temperature", 0.6))
    timeout      = int(parameters.get("timeout", 300))
    system_prompt = parameters.get("system_prompt", _DEFAULT_SYSTEM)

    # En modo 'shallow', reducir el timeout y pedir respuesta más concisa
    if depth == "shallow":
        timeout = min(timeout, 120)
        system_prompt = system_prompt + (
            "\n\nModo rápido: sé más conciso, limita la respuesta a los puntos más importantes."
        )

    # Verificar disponibilidad de Ollama
    status = check_ollama_status()
    if status["status"] != "online":
        return (
            f"⚠️ Ollama no está disponible ({status.get('error', 'sin detalles')}).\n"
            "Asegúrese de que el servicio Ollama esté corriendo en http://localhost:11434."
        )

    # Verificar que el modelo reasoner esté instalado
    cfg = get_ollama_config()
    reasoner_model = cfg.get("ollama_model_reasoner", "ornith:35b")
    installed      = status.get("models", [])

    model_to_use  = None
    fallback_note = ""
    for m in installed:
        if reasoner_model.split(":")[0] in m:
            model_to_use = m
            break

    if not model_to_use:
        # Fallback: usar modelo cognitivo
        model_to_use  = cfg.get("ollama_model_cognitive")
        fallback_note = (
            f"\n\n⚠️ Modelo reasoner '{reasoner_model}' no encontrado. "
            "Se usó el modelo cognitivo como alternativa."
        )

    if player:
        try:
            player.write_log(f"🔮 Agente Reasoner Ollama ({model_to_use}) razonando...")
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
