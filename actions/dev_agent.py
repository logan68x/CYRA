# -*- coding: utf-8 -*-
"""
actions/dev_agent.py — Agente de desarrollo para CYRA.

Las tareas de desarrollo y autorreparación se enrutan por el conmutador
multi-modelo (core.ai_router): Gemini en la nube primero (rápido y capaz),
con escalado automático a OmniRoute/Hermes (modelos grandes) si falla.
Ya no dependen del coder local lento (qwen3-coder, 17 GB en CPU).
"""

from __future__ import annotations


def dev_agent(parameters: dict, player=None) -> str:
    """
    Activa el agente de desarrollo para tareas de programación.

    Parámetros:
        project_name  (str) – Nombre del proyecto
        description   (str) – Descripción de la tarea de desarrollo
        language      (str) – Lenguaje de programación (default: 'python')
        action        (str) – 'create' | 'review' | 'debug' | 'explain'
    """
    project     = parameters.get("project_name", "")
    description = parameters.get("description", "")
    language    = parameters.get("language", "python")

    if not description:
        return "Por favor proporcione una descripción de la tarea de desarrollo."

    # ── Intento 1: Router multi-modelo (Gemini rápido, con escalado) ────────
    # Evita el coder local lento; usa el conmutador de modelos para
    # desarrollo/autorreparación y escala a modelos grandes si hace falta.
    try:
        from core.ai_router import route_request
        prompt = (
            f"[Tarea de desarrollo] acción={parameters.get('action', 'create')}, "
            f"lenguaje={language}, proyecto={project or 'sin proyecto'}.\n"
            f"{description}"
        )
        return route_request(prompt, task_type="code", max_tokens=2400)
    except Exception:
        pass

    # ── Intento 2: Usar auto_programmer ─────────────────────────────────────
    try:
        from actions.auto_programmer import auto_programmer
        return auto_programmer(parameters=parameters, player=player)
    except ImportError:
        pass
    except Exception as e:
        return f"Error en el agente de desarrollo: {e}"

    # ── Fallback informativo ─────────────────────────────────────────────────
    ctx = f" en el proyecto '{project}'" if project else ""
    return (
        f"Agente de desarrollo activado{ctx}. Tarea: {description}\n\n"
        "Para obtener asistencia de programación con IA local, instale Ollama: "
        "https://ollama.ai"
    )