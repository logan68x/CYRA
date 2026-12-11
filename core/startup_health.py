# -*- coding: utf-8 -*-
"""
core/startup_health.py — Sprint 5 / Punto 2: prompt al usuario para API keys.

OBJETIVO
========
Cuando un servicio del healthcheck falla (Telegram sin token, Google sin
cliente OAuth, etc.), CYRA debe avisar al usuario y darle una forma de
ingresar la API key. Esto módulo provee:

1. `missing_apis()` → lista de servicios que requieren API key y no la tienen.
2. `request_missing_api(name)` → actualiza el secreto y reintenta health.
3. `_startup_messages` → lista global de mensajes para que la UI los muestre
   al primer render (sidebar, dialog modal, etc.).

PATRÓN
======
La UI debe:

    from core.startup_health import missing_apis, request_missing_api, get_startup_messages

    for name, detail in get_startup_messages():
        # mostrar en panel lateral
        ...

    # Si el usuario pega la API key en un input:
    ok, msg = request_missing_api("telegram_bot_token", token_value)
    # Si ok=True, el secreto se cifró, se guardó, y se reintentó el health.

NO requiere integración con la UI directamente. La UI decide cómo
mostrar los mensajes. CYRA sólo provee la API y los side-effects.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

_BASE_DIR = Path(__file__).resolve().parent.parent

# Lista global de mensajes al startup. La UI los lee al renderizar.
_startup_messages: list[tuple[str, str]] = []
_startup_lock = threading.Lock()


def set_startup_messages(messages: list[tuple[str, str]]) -> None:
    """Reemplaza la lista global de mensajes al startup."""
    global _startup_messages
    with _startup_lock:
        _startup_messages = list(messages)


def get_startup_messages() -> list[tuple[str, str]]:
    """Devuelve (copia de) la lista de mensajes al startup."""
    with _startup_lock:
        return list(_startup_messages)


# Mapeo: nombre del servicio en health → nombre del secreto en ConfigRegistry.
# Si tu servicio necesita varios secrets, agregá un handler custom.
_SERVICE_TO_SECRET = {
    "telegram":     "telegram_bot_token",
    "google":       "google_client_id",
    "spotify":      "spotify_client_id",
    "instagram":    "instagram_access_token",
    "openrouter":   "openrouter_api_key",
    "gemini":       "gemini_api_key",
    "weather":      "weather_api_key",
}


def missing_apis() -> list[dict]:
    """Devuelve la lista de servicios del health que están caídos por falta
    de API key. Útil para que la UI muestre inputs y pida al usuario.

    Returns:
        Lista de dicts con:
            - service:   nombre del servicio (telegram, google, ...)
            - secret:    nombre del campo en ConfigRegistry
            - detail:    descripción del fallo (del health.scoreboard)
            - hint:      instrucción al usuario (cómo obtener la key)
    """
    try:
        from core.health import scoreboard
        board = scoreboard()
    except Exception as e:
        return [{"service": "health", "secret": None, "detail": str(e),
                 "hint": "Revisa core.health"}]

    out: list[dict] = []
    statuses = board.get("statuses") or {}
    for service, st in statuses.items():
        if not st.get("ok") and not st.get("skipped") and service in _SERVICE_TO_SECRET:
            out.append({
                "service": service,
                "secret": _SERVICE_TO_SECRET[service],
                "detail": st.get("detail", "Servicio no disponible"),
                "hint": _hint_for(service),
            })
    return out


def _hint_for(service: str) -> str:
    """Texto instructivo para el usuario según el servicio."""
    return {
        "telegram":   "Pedí un token a @BotFather en Telegram y pegalo aquí.",
        "google":     "Creá un OAuth Client en console.cloud.google.com.",
        "spotify":    "Creá una app en developer.spotify.com y copiá el Client ID.",
        "instagram":  "Conectá tu cuenta de Instagram en Meta for Developers.",
        "openrouter": "Creá una cuenta en openrouter.ai y generá una key.",
        "gemini":     "Generá una API key en aistudio.google.com.",
        "weather":    "Registrate en openweathermap.org y copiá la key.",
    }.get(service, "Revisá la documentación del servicio.")


def request_missing_api(secret_name: str, value: str) -> tuple[bool, str]:
    """Actualiza un secreto y vuelve a chequear el servicio correspondiente.

    Args:
        secret_name: nombre del campo en ConfigRegistry (ej: 'telegram_bot_token').
        value: valor crudo que pegó el usuario.

    Returns:
        (ok, message). ok=True si el secreto se guardó y el servicio responde OK
        después. ok=False si el servicio sigue caído.
    """
    value = (value or "").strip()
    if not value:
        return False, "El valor está vacío."
    if len(value) < 4:
        return False, "El valor es demasiado corto."

    try:
        from core.config_registry import get_registry
        reg = get_registry()
        reg.set_secret(secret_name, value)
    except Exception as e:
        return False, f"No se pudo guardar: {e}"

    # Verificar que el servicio ahora responde.
    service = next((s for s, sec in _SERVICE_TO_SECRET.items()
                    if sec == secret_name), None)
    if not service:
        return True, f"Secreto {secret_name} guardado."

    try:
        from core.health import service_status
        st = service_status(service)
        ok = bool(st.get("ok"))
        return ok, st.get("detail", "actualizado")
    except Exception as e:
        return False, f"Secreto guardado pero health falló: {e}"


__all__ = [
    "set_startup_messages",
    "get_startup_messages",
    "missing_apis",
    "request_missing_api",
]
