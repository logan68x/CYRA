# -*- coding: utf-8 -*-
"""Handler del módulo de visión (carga perezosa).

Sprint 4 — Adopción de `@cyra_tool` (Camino 1).
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTAS.
# ---------------------------------------------------------------------------
def screen_vision(parameters: dict, player=None, speak=None):
    from actions.screen_vision import screen_vision as _impl
    return _impl(parameters, player=player)


def screen_process(parameters: dict, player=None, speak=None):
    from actions.screen_vision import screen_vision as _impl
    return _impl(parameters, player=player)


def camera_vision(parameters: dict, player=None, speak=None):
    from actions.camera_vision import camera_vision as _impl
    return _impl(parameters, player=player)


def vision_guardian(parameters: dict, player=None, speak=None):
    from actions.vision_guardian import vision_guardian as _impl
    return _impl(parameters, player=player)


# ---------------------------------------------------------------------------
# v2 — adoptadas con @cyra_tool.
# ---------------------------------------------------------------------------
def _legacy_params(**kwargs) -> dict:
    return {k: v for k, v in kwargs.items() if v is not None and v != ""}


def _screen_vision_v2_impl(action: str = "analyze", question: str = "",
                            region: str = "", timeout: int = 10) -> dict:
    """Analiza la pantalla actual.

    Args:
        action: "analyze" | "question" | "ocr" | "describe".
        question: pregunta específica para la pantalla.
        region: "full" | "left" | "right" | "center".
        timeout: segundos a esperar antes de capturar.
    """
    norm_action = str(action or "analyze").lower().strip()
    mapped_action = "read" if norm_action == "ocr" else norm_action
    params = _legacy_params(action=mapped_action, question=question, region=region,
                            timeout=timeout)
    from actions.screen_vision import screen_vision as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _screen_process_v2_impl(action: str = "apps", process_name: str = "") -> dict:
    """Procesos visibles en la pantalla o por nombre.

    Args:
        action: "apps" | "windows" | "by_name".
        process_name: nombre del proceso a buscar.
    """
    norm_action = str(action or "apps").lower().strip()
    if norm_action == "by_name" and process_name:
        question = f"¿Está visible o en ejecución '{process_name}' en la pantalla?"
    elif norm_action == "windows":
        question = "Lista las ventanas abiertas y visibles en la pantalla actual."
    else:
        question = "Lista las aplicaciones activas visibles en la pantalla actual."
    params = _legacy_params(action="question", question=question)
    from actions.screen_vision import screen_vision as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _camera_vision_v2_impl(action: str = "analyze", question: str = "",
                            camera_index: int = 0, save_path: str = "") -> dict:
    """Analiza el frame de la cámara.

    Args:
        action: "analyze" | "capture" | "describe" | "face_id".
        question: pregunta específica sobre el frame.
        camera_index: índice de la cámara (0 por defecto).
        save_path: ruta para guardar la captura (opcional).
    """
    norm_action = str(action or "analyze").lower().strip()
    action_map = {"capture": "capture_photo", "face_id": "identify"}
    mapped_action = action_map.get(norm_action, norm_action)
    params = _legacy_params(action=mapped_action, question=question,
                            camera_index=camera_index, save_path=save_path)
    from actions.camera_vision import camera_vision as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _vision_guardian_v2_impl(action: str = "status", interval: int = 5,
                              enabled: bool = None) -> dict:
    """Vigilancia visual continua.

    Args:
        action: "status" | "start" | "stop" | "alert".
        interval: segundos entre checks.
        enabled: para start/stop (true/false).
    """
    params: dict = {"action": action}
    if interval:
        params["interval"] = interval
    if enabled is not None:
        params["enabled"] = enabled
    from actions.vision_guardian import vision_guardian as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


try:
    from core.tool_decorators import cyra_tool

    screen_vision_v2 = cyra_tool(
        name="screen_vision_v2",
        description=(
            "Analiza la pantalla actual: describe, responde preguntas sobre "
            "lo visible, hace OCR, captura regiones."
        ),
        permissions=["screen"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_screen_vision_v2_impl)

    screen_process_v2 = cyra_tool(
        name="screen_process_v2",
        description=(
            "Lista las apps/ventanas activas o busca un proceso por nombre."
        ),
        permissions=["screen"],
        latency_hint="fast",
        dry_run_safe=True,
    )(_screen_process_v2_impl)

    camera_vision_v2 = cyra_tool(
        name="camera_vision_v2",
        description=(
            "Analiza el frame de la cámara: describe, responde preguntas, "
            "reconoce rostros, captura imagen."
        ),
        permissions=["camera"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_camera_vision_v2_impl)

    vision_guardian_v2 = cyra_tool(
        name="vision_guardian_v2",
        description=(
            "Vigilancia visual continua: start/stop/status del guardián."
        ),
        permissions=["camera"],
        latency_hint="medium",
        dry_run_safe=True,
    )(_vision_guardian_v2_impl)

except Exception:  # noqa: BLE001
    screen_vision_v2 = _screen_vision_v2_impl
    screen_process_v2 = _screen_process_v2_impl
    camera_vision_v2 = _camera_vision_v2_impl
    vision_guardian_v2 = _vision_guardian_v2_impl
