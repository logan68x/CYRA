# -*- coding: utf-8 -*-
"""Handler del módulo de navegación web (carga perezosa).

Sprint 4 — Adopción de `@cyra_tool` (Camino 1).
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTAS (5 tools).
# ---------------------------------------------------------------------------
def browser_control(parameters: dict, player=None, speak=None):
    from actions.browser_control import browser_control as _impl
    return _impl(parameters, player=player)


def visual_click(parameters: dict, player=None, speak=None):
    from actions.visual_click import visual_click as _impl
    return _impl(parameters, player=player)


def web_search(parameters: dict, player=None, speak=None):
    from actions.web_search import web_search as _impl
    return _impl(parameters, player=player)


def agent_reach(parameters: dict, player=None, speak=None):
    from actions.agent_reach import agent_reach as _impl
    return _impl(parameters, player=player)


def flight_finder(parameters: dict, player=None, speak=None):
    from actions.flight_finder import flight_finder as _impl
    return _impl(parameters, player=player)


def web_navigator(parameters: dict, player=None, speak=None):
    from actions.web_navigator import web_navigator as _impl
    return _impl(parameters, player=player, speak=speak)


# ---------------------------------------------------------------------------
# v2 — adoptadas con @cyra_tool. Cada una delega al legacy pasando dict.
# ---------------------------------------------------------------------------
def _legacy_params(**kwargs) -> dict:
    """Construye un parameters dict a partir de kwargs no nulos."""
    return {k: v for k, v in kwargs.items() if v is not None and v != ""}


def _browser_control_v2_impl(action: str = "navigate", url: str = "",
                              query: str = "", download_path: str = "") -> dict:
    """Controla el navegador: navegar, buscar, hacer scroll, descargar.

    Args:
        action: "navigate" | "search" | "scroll" | "download" | "screenshot".
        url: URL a navegar.
        query: texto a buscar.
        download_path: ruta de descarga.
    """
    params = _legacy_params(action=action, url=url, query=query, download_path=download_path)
    from actions.browser_control import browser_control as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _visual_click_v2_impl(target: str = "", x: int = 0, y: int = 0,
                          description: str = "") -> dict:
    """Hace click en la pantalla por coordenadas o descripción visual."""
    params = _legacy_params(target=target, x=x, y=y, description=description)
    from actions.visual_click import visual_click as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _web_search_v2_impl(query: str = "", limit: int = 10,
                        engine: str = "brave") -> dict:
    """Búsqueda web.

    Args:
        query: texto a buscar.
        limit: máximo de resultados.
        engine: "brave" | "google" | "duckduckgo".
    """
    params = _legacy_params(query=query, limit=limit, engine=engine)
    from actions.web_search import web_search as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _agent_reach_v2_impl(task: str = "", url: str = "",
                         max_steps: int = 10) -> dict:
    """Navegación autónoma: le da una tarea al agente navegador y la ejecuta.

    Args:
        task: descripción de la tarea en lenguaje natural.
        url: URL inicial (opcional).
        max_steps: tope de pasos del agente.
    """
    params = _legacy_params(task=task, url=url, max_steps=max_steps)
    from actions.agent_reach import agent_reach as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _flight_finder_v2_impl(origin: str = "", destination: str = "",
                            date: str = "", return_date: str = "",
                            passengers: int = 1) -> dict:
    """Busca vuelos entre dos aeropuertos/ciudades.

    Args:
        origin: código IATA o ciudad de origen.
        destination: código IATA o ciudad de destino.
        date: fecha YYYY-MM-DD de salida.
        return_date: fecha YYYY-MM-DD de regreso.
        passengers: cantidad de pasajeros.
    """
    params = _legacy_params(origin=origin, destination=destination,
                            date=date, return_date=return_date,
                            passengers=passengers)
    from actions.flight_finder import flight_finder as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _web_navigator_v2_impl(operation: str = "status", task: str = "",
                            url: str = "", index: int = -1, text: str = "",
                            name: str = "", value: str = "", submit: bool = False,
                            direction: str = "down", amount: int = 5,
                            max_steps: int = 10) -> dict:
    """Navegador web real de CYRA sobre el Chrome del usuario (con sesiones).

    Args:
        operation: status|launch|snapshot|goto|click|fill|scroll|back|screenshot|task.
        task: tarea en lenguaje natural (operation=task). Ej: "buscá el precio del
              dólar blue en ámbito.com y decime el valor".
        url: URL a navegar (goto) o punto de partida (task).
        index: índice del elemento en el snapshot (click/fill).
        text: texto visible del elemento a clickear.
        name: nombre/placeholder del campo a completar.
        value: texto a escribir (fill).
        submit: presionar Enter tras escribir (fill).
        direction: up|down (scroll).
        amount: cantidad de scroll.
        max_steps: tope de pasos de la tarea.
    """
    params = _legacy_params(operation=operation, task=task, url=url,
                            text=text, name=name, value=value,
                            direction=direction, amount=amount,
                            max_steps=max_steps, submit=submit)
    if index is not None and int(index) >= 0:
        params["index"] = int(index)
    from actions.web_navigator import web_navigator as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


try:
    from core.tool_decorators import cyra_tool

    browser_control_v2 = cyra_tool(
        name="browser_control_v2",
        description=(
            "Controla el navegador: navigate, search, scroll, download, screenshot."
        ),
        permissions=["network"],
        latency_hint="medium",
        dry_run_safe=True,
    )(_browser_control_v2_impl)

    visual_click_v2 = cyra_tool(
        name="visual_click_v2",
        description=(
            "Hace click en pantalla por coordenadas (x,y) o por descripción "
            "visual del elemento."
        ),
        permissions=["screen"],
        latency_hint="fast",
        dry_run_safe=True,
    )(_visual_click_v2_impl)

    web_search_v2 = cyra_tool(
        name="web_search_v2",
        description=(
            "Búsqueda web en Brave/Google/DuckDuckGo. Devuelve top-N resultados."
        ),
        permissions=["network"],
        latency_hint="medium",
        dry_run_safe=True,
    )(_web_search_v2_impl)

    agent_reach_v2 = cyra_tool(
        name="agent_reach_v2",
        description=(
            "Navegación autónoma: el agente ejecuta una tarea en lenguaje "
            "natural paso a paso sobre el navegador."
        ),
        permissions=["network"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_agent_reach_v2_impl)

    flight_finder_v2 = cyra_tool(
        name="flight_finder_v2",
        description=(
            "Busca vuelos entre dos orígenes/destinos con fechas y "
            "cantidad de pasajeros."
        ),
        permissions=["network"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_flight_finder_v2_impl)

    web_navigator_v2 = cyra_tool(
        name="web_navigator_v2",
        description=(
            "Navegador web real sobre el Chrome del usuario (CDP): lee la página "
            "actual (snapshot), navega, hace click, escribe en campos, scrollea, "
            "y ejecuta tareas multi-paso en lenguaje natural verificando cada paso. "
            "Reutiliza las sesiones ya iniciadas en el navegador."
        ),
        permissions=["network", "screen"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_web_navigator_v2_impl)

except Exception:  # noqa: BLE001
    browser_control_v2 = _browser_control_v2_impl
    visual_click_v2 = _visual_click_v2_impl
    web_search_v2 = _web_search_v2_impl
    agent_reach_v2 = _agent_reach_v2_impl
    flight_finder_v2 = _flight_finder_v2_impl
    web_navigator_v2 = _web_navigator_v2_impl
