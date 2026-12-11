# -*- coding: utf-8 -*-
"""Handler del módulo Google Suite (carga perezosa).

Sprint 4 — Adopción de `@cyra_tool` (Camino 1).
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTAS.
# ---------------------------------------------------------------------------
def gmail_control(parameters: dict, player=None, speak=None):
    from actions.gmail_control import gmail_control as _impl
    return _impl(parameters, player=player)


def google_drive(parameters: dict, player=None, speak=None):
    from actions.google_drive import google_drive as _impl
    return _impl(parameters, player=player)


def google_maps(parameters: dict, player=None, speak=None):
    import time
    from actions.google_maps import google_maps as _impl
    result = _impl(parameters, player=player)
    # Post-procesamiento: si se abrió un mapa, leer la pantalla para datos reales.
    if isinstance(result, str) and result.startswith("MAP_OPENED|"):
        parts = result.split("|")
        map_action = parts[1] if len(parts) > 1 else ""
        time.sleep(3)  # esperar a que Google Maps cargue
        try:
            from actions.screen_vision import screen_vision as _screen_vision
            if map_action in ("directions", "directions_nearest"):
                vision_q = (
                    "Lee los datos de la ruta que muestra Google Maps en pantalla: "
                    "el nombre/dirección del destino, el tiempo estimado, la distancia, "
                    "y el nombre de la vía principal. Responde con esos datos de forma concisa."
                )
            else:
                vision_q = (
                    "Lee los resultados que muestra Google Maps en pantalla: "
                    "los nombres de los lugares, sus direcciones, calificaciones y distancias. "
                    "Lista los primeros 3-4 resultados de forma concisa."
                )
            sv_result = _screen_vision(parameters={"action": "question", "question": vision_q}, player=player)
            if sv_result:
                result = sv_result
        except Exception:
            result = result.split("|")[-1] if "|" in result else result
    return result


def google_calendar(parameters: dict, player=None, speak=None):
    from actions.google_calendar import google_calendar as _impl
    return _impl(parameters, player=player)


# ---------------------------------------------------------------------------
# v2 — adoptadas con @cyra_tool.
# ---------------------------------------------------------------------------
def _legacy_params(**kwargs) -> dict:
    return {k: v for k, v in kwargs.items() if v is not None and v != ""}


def _gmail_control_v2_impl(action: str = "inbox", query: str = "",
                            label: str = "", message_id: str = "",
                            to: str = "", subject: str = "",
                            body: str = "", max_results: int = 20) -> dict:
    """Gestiona Gmail: listar (inbox), leer, buscar, enviar, responder, archivar.

    Args:
        action: "inbox" (o "list") | "read" | "search" | "send" | "reply" | "archive" | "delete" | "mark_read" | "labels".
        query: búsqueda (formato Gmail search).
        label: reservado (no usado por legacy).
        message_id: id del mensaje.
        to: destinatario para send.
        subject: asunto del mensaje.
        body: cuerpo del mensaje.
        max_results: tope de resultados para inbox/search.
    """
    norm_action = str(action or "inbox").lower().strip()
    action_map = {"list": "inbox", "label": "labels"}
    mapped_action = action_map.get(norm_action, norm_action)
    params = _legacy_params(
        action=mapped_action,
        query=query,
        label=label,
        message_id=message_id,
        to=to,
        subject=subject,
        body=body,
        count=max_results,
    )
    from actions.gmail_control import gmail_control as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _google_drive_v2_impl(action: str = "list", query: str = "",
                           file_id: str = "", name: str = "",
                           parent_id: str = "") -> dict:
    """Gestiona Google Drive: listar, buscar, subir, descargar, mover.

    Args:
        action: "list" | "search" | "upload" | "download" | "move" | "delete".
        query: nombre o parte del nombre a buscar.
        file_id: id del archivo en Drive.
        name: nombre para upload.
        parent_id: id de carpeta destino para move.
    """
    params = _legacy_params(action=action, query=query, file_id=file_id,
                            name=name, parent_id=parent_id)
    from actions.google_drive import google_drive as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _google_maps_v2_impl(action: str = "search", query: str = "",
                          origin: str = "", destination: str = "",
                          mode: str = "driving") -> dict:
    """Google Maps: búsqueda de lugares, rutas, lugares cercanos.

    Args:
        action: "search" | "directions" | "directions_nearest" | "place_details".
        query: lugar a buscar.
        origin: punto de partida.
        destination: destino.
        mode: "driving" | "walking" | "transit" | "bicycling".
    """
    params = _legacy_params(action=action, query=query, origin=origin,
                            destination=destination, mode=mode)
    # Reutilizar el wrapper legacy que ya tiene el post-processing de pantalla.
    return google_maps(params, player=None)


def _google_calendar_v2_impl(action: str = "list", date: str = "",
                              days: int = 7, event_id: str = "",
                              title: str = "", start: str = "",
                              end: str = "", description: str = "") -> dict:
    """Google Calendar: listar, crear, modificar, eliminar eventos.

    Args:
        action: "list" | "create" | "edit" (o "update") | "delete" | "today".
        date: fecha YYYY-MM-DD para list/create.
        days: rango de días para list (`days_ahead`).
        event_id: id del evento.
        title: título del evento (`summary`).
        start: ISO8601 o YYYY-MM-DD HH:MM inicio.
        end: ISO8601 o YYYY-MM-DD HH:MM fin.
        description: descripción.
    """
    norm_action = str(action or "list").lower().strip()
    effective_days = days
    if norm_action == "today":
        mapped_action = "list"
        effective_days = 1
    elif norm_action == "update":
        mapped_action = "edit"
    else:
        mapped_action = norm_action
    params = _legacy_params(
        action=mapped_action,
        date=date,
        days_ahead=effective_days,
        event_id=event_id,
        summary=title,
        start=start or date,
        end=end,
        description=description,
    )
    from actions.google_calendar import google_calendar as _impl
    out = _impl(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


try:
    from core.tool_decorators import cyra_tool

    gmail_control_v2 = cyra_tool(
        name="gmail_control_v2",
        description=(
            "Gestiona Gmail: listar correos (con filtros), leer, buscar, "
            "enviar, archivar, etiquetar."
        ),
        permissions=["network"],
        latency_hint="medium",
        requires_secrets=["google_client_id"],
        dry_run_safe=True,
    )(_gmail_control_v2_impl)

    google_drive_v2 = cyra_tool(
        name="google_drive_v2",
        description=(
            "Gestiona Google Drive: listar, buscar, subir, descargar, mover, "
            "borrar archivos."
        ),
        permissions=["network"],
        latency_hint="medium",
        requires_secrets=["google_client_id"],
        dry_run_safe=True,
    )(_google_drive_v2_impl)

    google_maps_v2 = cyra_tool(
        name="google_maps_v2",
        description=(
            "Google Maps: búsqueda de lugares, indicaciones de ruta, lugares "
            "cercanos. Incluye lectura de pantalla para datos en tiempo real."
        ),
        permissions=["network", "screen"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_google_maps_v2_impl)

    google_calendar_v2 = cyra_tool(
        name="google_calendar_v2",
        description=(
            "Google Calendar: listar eventos (hoy/rango), crear, modificar, "
            "eliminar."
        ),
        permissions=["network"],
        latency_hint="medium",
        requires_secrets=["google_client_id"],
        dry_run_safe=True,
    )(_google_calendar_v2_impl)

except Exception:  # noqa: BLE001
    gmail_control_v2 = _gmail_control_v2_impl
    google_drive_v2 = _google_drive_v2_impl
    google_maps_v2 = _google_maps_v2_impl
    google_calendar_v2 = _google_calendar_v2_impl
