# -*- coding: utf-8 -*-
"""
core/tool_dispatcher.py — Despachador centralizado de herramientas para CYRA.

Maneja la ejecución asíncrona y segura de herramientas actions, control de acceso por plan,
y aislamiento de fallos para evitar caídas del asistente.
"""
from __future__ import annotations
import asyncio
from typing import Any, Callable, Dict, Optional
from concurrent.futures import ThreadPoolExecutor

from core.logger import get_logger

log = get_logger("cyra.tool_dispatcher")
# Executor global para herramientas síncronas bloqueantes
_TOOL_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="cyra_tool_worker")


def get_tool_executor() -> ThreadPoolExecutor:
    """Devuelve el ThreadPoolExecutor compartido para herramientas bloqueantes."""
    return _TOOL_EXECUTOR


async def run_action_unchecked(
    loop: asyncio.AbstractEventLoop,
    action_fn: Optional[Callable],
    name: str,
    *args: Any,
    **kwargs: Any,
) -> Any:
    """Ejecuta una acción en el pool compartido cuando el permiso ya fue verificado."""
    if action_fn is None or not callable(action_fn):
        return f"La herramienta '{name}' no está disponible o no se encuentra instalada en este entorno."
    try:
        return await loop.run_in_executor(_TOOL_EXECUTOR, lambda: action_fn(*args, **kwargs))
    except Exception as exc:
        log.error("Error al ejecutar '%s': %s", name, exc, exc_info=True)
        return f"Error al ejecutar '{name}': {exc}"

# Herramientas que solo deben ejecutarse con confirmación explícita del usuario.
# Evita que CYRA ejecute acciones mutantes/autónomas no solicitadas.
AUTO_CONFIRM_REQUIRED_TOOLS = {
    "self_edit",
    "terminal_agent",
    "morning_brief",
    "sleep_mode",
    "auto_programmer",
}

# Herramientas declaradas históricamente cuyo backend en actions/ es solo un stub.
# No deben exponerse al modelo ni reportar éxito simulado.
STUB_TOOLS = frozenset({
    "smart_home",
    "tiktok_analyzer",
    "vision_guardian",
    "screen_reader",
    "accessibility_overlay",
    "rgb_control",
    "game_updater",
    "accessibility",
    "micro_movement_control",
})


def filter_active_declarations(
    declarations: list[dict],
    extra_disabled: set[str] | frozenset[str] = frozenset(),
) -> list[dict]:
    """Filtra herramientas stub o deshabilitadas antes de exponerlas a un modelo."""
    blocked = STUB_TOOLS | frozenset(extra_disabled or ())
    return [item for item in declarations if item.get("name") not in blocked]


def stub_tool_response(tool_name: str) -> dict[str, Any]:
    """Respuesta honesta y uniforme cuando se invoca una herramienta stub."""
    return {
        "result": (
            f"La herramienta '{tool_name}' no está implementada en esta versión de CYRA "
            "(sin integración real de hardware o servicio)."
        ),
        "stub": True,
        "implemented": False,
    }


async def safe_run_action(
    loop: asyncio.AbstractEventLoop,
    func: Optional[Callable],
    tool_name: str,
    *args: Any,
    **kwargs: Any
) -> Any:
    """
    Ejecuta una función de herramienta en un hilo secundario de forma segura.
    Verifica que la función exista, permisos de plan y confirmación explícita
    para herramientas autónomas/mutantes.
    """
    if func is None:
        log.warning("La herramienta '%s' no está disponible o no se pudo importar.", tool_name)
        return f"La herramienta '{tool_name}' no está disponible actualmente."

    confirmed = kwargs.get("_confirmed", False)
    allowed, msg = check_tool_permission(tool_name, confirmed=confirmed)
    if not allowed:
        log.warning("Ejecución bloqueada para '%s': %s", tool_name, msg)
        return msg

    try:
        return await loop.run_in_executor(_TOOL_EXECUTOR, lambda: func(*args, **kwargs))
    except Exception as exc:
        log.error("Error al ejecutar la herramienta '%s': %s", tool_name, exc, exc_info=True)
        return f"Ocurrió un error al ejecutar '{tool_name}': {exc}"


def check_tool_permission(tool_name: str, confirmed: bool = False) -> tuple[bool, Optional[str]]:
    """
    Verifica si el plan del usuario permite ejecutar la herramienta solicitada.
    Devuelve (permitido, mensaje_error_o_upgrade).
    """
    try:
        from config.session import load_session
        from config.plans import tool_allowed, upgrade_message

        sess = load_session()
        plan = (sess or {}).get("plan", "Free")

        if isinstance(tool_name, str) and tool_name.startswith("mcp__"):
            from core.mcp_client import mcp_tool_policy
            policy = mcp_tool_policy(tool_name, plan=plan)
            if not policy.get("allowed"):
                reason = policy.get("reason") or "Herramienta MCP no autorizada."
                log.info("Acceso MCP denegado por política/plan '%s' para '%s'", plan, tool_name)
                return False, reason
            if policy.get("confirm_required") and not confirmed:
                msg = (
                    f"'{tool_name}' es una herramienta externa MCP y requiere confirmación explícita del usuario."
                )
                log.warning("Herramienta MCP '%s' bloqueada por falta de confirmación.", tool_name)
                return False, msg
            return True, None

        if not tool_allowed(plan, tool_name):
            msg = upgrade_message(tool_name)
            log.info("Acceso denegado por plan '%s' para herramienta '%s'", plan, tool_name)
            return False, msg
    except Exception as err:
        msg = "No se pudo verificar el permiso de la herramienta; la ejecucion fue bloqueada."
        log.error("Control de acceso bloqueado para '%s': %s", tool_name, err)
        return False, msg

    if tool_name in AUTO_CONFIRM_REQUIRED_TOOLS and not confirmed:
        msg = (
            f"'{tool_name}' requiere confirmación explícita del usuario. "
            "No se ejecutará de forma autónoma."
        )
        log.warning("Herramienta autónoma '%s' bloqueada por falta de confirmación.", tool_name)
        return False, msg

    return True, None
