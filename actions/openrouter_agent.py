"""Delegación de tareas de texto.

Conservamos el nombre histórico ``openrouter_agent`` para no romper
prompts ni llamadas internas, pero la función ahora rutea por el
conmutador ``core.ai_router`` que aplica la cadena priorizada y baja
automáticamente al siguiente candidato cuando uno falla. Nunca devuelve
un mensaje de "falta la API key de OpenRouter" como respuesta: o entrega
resultado, o devuelve un diagnóstico accionable.
"""
from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _legacy_key() -> str:
    """Lee la clave de OpenRouter del archivo de claves (compatibilidad)."""
    api_file = BASE_DIR / "config" / "api_keys.json"
    if not api_file.exists():
        return ""
    try:
        data = json.loads(api_file.read_text(encoding="utf-8"))
        return str(data.get("openrouter_api_key") or "").strip()
    except Exception:
        return ""


def openrouter_agent(query: str, model: str = "gemini-3.8-flash") -> str:
    """Delega una tarea al conmutador de modelos de CYRA.

    ``model`` se acepta por compatibilidad pero ya no fuerza un proveedor:
    el router usa la cadena priorizada. Si CYRA detecta que un proveedor
    falla (sin clave, sin cuota, sin red), prueba el siguiente.
    """
    try:
        from core.ai_router import route_request
        return route_request(
            query=query,
            task_type="research",
            max_tokens=1500,
            model_override=None,
        )
    except Exception as exc:
        return (
            "No pude completar la tarea con los modelos configurados. "
            f"Motivo técnico: {exc}. Si el problema continúa, revise "
            "Acerca de → Motor de IA para ver el estado de los proveedores."
        )


def is_legacy_cloud_configured() -> bool:
    """Indica si existe una clave de OpenRouter.ai (cloud) configurada."""
    return bool(_legacy_key())
