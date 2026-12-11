"""Herramientas explícitas de DeepSeek Harness para CYRA."""
from __future__ import annotations

from core.harness_bridge import harness_status, request_improvement_plan


def harness_status_tool(parameters: dict | None = None, player=None, speak=None) -> dict:
    """Devuelve el estado del ejecutable y de las políticas de seguridad."""
    return harness_status()


def harness_improvement_plan_tool(parameters: dict | None = None, player=None, speak=None) -> dict:
    """Solicita un plan; nunca aplica cambios por sí mismo."""
    parameters = parameters or {}
    goal = str(parameters.get("goal") or "").strip()
    if not goal:
        return {"ok": False, "error": "Falta goal: describe qué debe mejorar CYRA."}
    files = parameters.get("files") or []
    if not isinstance(files, list):
        files = [str(files)]
    return request_improvement_plan(goal, [str(item) for item in files[:20]])
