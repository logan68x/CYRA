# -*- coding: utf-8 -*-
"""
agent/cyra_orchestrator.py
==========================
Orquestador del equipo de agentes CYRA.

Recibe una petición del usuario, la clasifica en uno o varios roles
sociales, elige el modelo adecuado (Ollama → 9router) y devuelve la
respuesta.

Si la intención es **preguntar por el equipo de agentes**, el orquestador
delega en `agent.agent_introspection` para responder con datos vivos del
Vault canónico (no improvisa con el LLM).

Uso programático:

    from agent.cyra_orchestrator import handle
    out = handle("Redactame un correo para mi socia pidiendo disculpas")
    print(out["text"], out["agents"])

    info = handle("¿Cuántos agentes trabajan para vos?")
    print(info["text"])

CLI:

    python -m agent.cyra_orchestrator "Tu petición aquí"
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Introspección de agentes (consulta en vivo al Vault de Obsidian).
try:
    from agent.agent_introspection import (
        is_about_agents,
        answer_about_agents,
        count_agents,
        list_agents as _list_agents_introspect,
        describe_agent,
        search_agents,
    )
    HAS_INTROSPECTION = True
except Exception:
    HAS_INTROSPECTION = False

KEYWORDS = {
    # rol -> lista de disparadores (en español)
    "secretary":     ["agenda", "recordatorio", "acta", "resumí", "resumir", "redacta este correo", "redactame un correo"],
    "researcher":    ["investig", "busca sobre", "qué se sabe de", "infórmate sobre"],
    "analyst":       ["analiza estos datos", "csv", "métricas", "kpi", "dashboard", "tabla con"],
    "writer":        ["redacta", "escribe un artículo", "escribime un copy", "storytelling", "cuento"],
    "translator":    ["traduc", "traducción", "translate"],
    "coder":         ["código", "función", "script", "programa", "python", "refactor"],
    "cyber":         ["seguridad", "hardening", "cve", "pentest", "vulnerabilidad"],
    "sales":         ["venta", "cliente", "cotización", "factura", "presupuesto"],
    "support":       ["ticket", "queja", "reclamo", "soporte"],
    "finance":       ["finanzas", "contabilidad", "iva", "balance", "conciliar"],
    "legal":         ["contrato", "cláusula", "legal", "rgpd", "abogado"],
    "marketing":     ["marketing", "campaña", "publicación", "seo"],
    "designer":      ["diseño", "paleta", "brief"],
    "teacher":       ["explicame", "enseñame", "tutor", "evaluá"],
    "psych":         ["ansiedad", "estrés", "me siento", "triste", "terapia"],
    "coach":         ["meta", "hábito", "okr", "plan 30"],
    "negotiator":    ["negociar", "contraoferta", "zopa"],
    "strategist":    ["estrategia", "plan 90", "foda"],
    "doctor":        ["síntoma", "me duele", "fiebre", "salud"],
    "engineer":      ["diseño técnico", "spec", "ingeniería", "cálculo"],
    "scientist":     ["hipótesis", "experimento", "paper", "arxiv"],
    "journalist":    ["nota", "periodismo", "cobertura", "entrevist"],
    "diplomat":       ["mediar", "diplomacia", "conflicto entre"],
    "philosopher":   ["dilema ético", "ética de", "filosof"],
    "curator":       ["curad", "seleccion", "taxonomía"],
    "storyteller":   ["cuento", "narrativa", "historia de ficción"],
    "trader":        ["acción", "bono", "cripto", "análisis técnico", "stop loss"],
    "recruiter":     ["cv", "candidato", "entrevista laboral"],
    "tester":        ["test", "qa", "fuzz", "edge case"],
    "archivist":     ["archiv", "vault", "obsidian"],
}


def classify(prompt: str) -> list[str]:
    p = prompt.lower()
    matched = []
    for role, kws in KEYWORDS.items():
        for kw in kws:
            if kw in p:
                matched.append(role)
                break
    if not matched:
        matched = ["writer"]  # default razonable
    return matched


def route_to_model(role: str) -> tuple[str, str]:
    """Devuelve (provider, model_id) en función del rol."""
    if role == "coder":
        return "ollama", "qwen3-coder:latest"
    return "ollama", "huihui_ai/qwen3.5-abliterated:27b-Claude-4.6-Opus-q4_K"


def _call(provider: str, model: str, prompt: str) -> str:
    if provider == "ollama":
        from core.ollama_client import query_ollama
        return query_ollama(prompt, model=model, timeout=120)
    raise RuntimeError(f"provider {provider} no soportado en orquestador mínimo")


def handle(prompt: str) -> dict:
    # 0) Si la pregunta es sobre el equipo de agentes → responder con
    #    la información del Vault (sin gastar tokens del LLM).
    if HAS_INTROSPECTION and is_about_agents(prompt):
        text = answer_about_agents(prompt)
        return {
            "agents": ["agent-introspection"],
            "provider": "vault",
            "model": "obsidian/09-Agents/CYRA-Agents",
            "text": text,
            "source": "introspection",
        }

    # 1) Flujo normal: clasificar → enrutar → LLM
    roles = classify(prompt)
    provider, model = route_to_model(roles[0])
    system = (
        "Sos CYRA, el sistema cognitivo ejecutivo del usuario. "
        f"Estás ejerciendo el rol: {roles[0]}. "
        "Respondé en español rioplatense, claro y útil."
    )
    text = _call(provider, model, f"{system}\n\nUsuario: {prompt}")
    return {
        "agents": roles,
        "provider": provider,
        "model": model,
        "text": text,
    }


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "¿Cuántos agentes trabajan para vos?"
    out = handle(q)
    print(json.dumps(out, ensure_ascii=False, indent=2))