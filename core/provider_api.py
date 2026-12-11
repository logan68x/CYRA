# -*- coding: utf-8 -*-
"""
core/provider_api.py — API JSON-serializable para el wizard de providers (Sprint 7).

PROPÓSITO
=========
`core/provider_wizard` está pensado para uso programático Python.
La UI necesita consumirlo vía fetch HTTP (no vía pywebview, que no está
expuesto en main.py). Este módulo envuelve la API del wizard en funciones
que devuelven dicts JSON-serializables, listas para serializar con
`json.dumps()` y servir vía HTTP.

API
===
    from core.provider_api import (
        api_list_providers,        # GET /api/providers
        api_get_chosen,           # GET /api/chosen
        api_choose,               # POST /api/choose
        api_save_api_key,         # POST /api/save_key
        api_missing_apis,         # GET /api/missing
        api_full_state,           # GET /api/state
    )

    state = api_full_state()
    # → {
    #   "wizard": {"done": True, "chosen": {...}},
    #   "providers": [{"id": ..., "available": ..., "reason": ...}, ...],
    #   "missing": [{"service": "telegram", "secret": "...", ...}, ...],
    # }
"""
from __future__ import annotations

from typing import Any

from core import provider_wizard as _pw
from core import startup_health as _sh


def _serialize_providers() -> list[dict]:
    """Lista de providers en formato JSON-serializable."""
    providers = _pw.detect_providers()
    for p in providers:
        # Mantener solo campos JSON-friendly.
        p.setdefault("hint", "")
        p.setdefault("is_local", False)
        p.setdefault("free_tier", False)
    return providers


def _serialize_missing() -> list[dict]:
    """Lista de servicios con API key faltante en formato JSON."""
    missing = _sh.missing_apis()
    return [
        {
            "service": m["service"],
            "secret": m["secret"],
            "detail": m["detail"],
            "hint": m["hint"],
        }
        for m in missing
    ]


def api_list_providers() -> dict:
    """GET /api/providers — Lista los providers y su estado."""
    return {
        "ok": True,
        "providers": _serialize_providers(),
        "wizard_done": _pw.is_wizard_done(),
    }


def api_get_chosen() -> dict:
    """GET /api/chosen — Devuelve la elección actual del wizard."""
    chosen = _pw.get_chosen()
    return {
        "ok": True,
        "chosen": chosen,    # None si el wizard nunca se ejecutó
    }


def api_choose(provider_id: str) -> dict:
    """POST /api/choose — Elige un provider como default_ai_model.

    Body JSON: {"provider_id": "opencode-go"}
    """
    if not provider_id or not isinstance(provider_id, str):
        return {"ok": False, "error": "provider_id requerido (string)"}
    ok = _pw.choose_provider(provider_id)
    if not ok:
        return {"ok": False, "error": f"provider_id desconocido: {provider_id}"}
    _pw.mark_wizard_done()
    return {
        "ok": True,
        "provider_id": provider_id,
        "model": _pw.PROVIDER_TO_DEFAULT_MODEL.get(provider_id),
        "chosen": _pw.get_chosen(),
    }


def api_save_api_key(secret_name: str, value: str) -> dict:
    """POST /api/save_key — Guarda una API key cifrada.

    Body JSON: {"secret_name": "telegram_bot_token", "value": "..."}
    """
    if not secret_name or not value:
        return {"ok": False, "error": "secret_name y value requeridos"}
    # Validación mínima.
    value = (value or "").strip()
    if len(value) < 4:
        return {"ok": False, "error": "API key demasiado corta (mínimo 4 chars)"}

    # Guardar cifrado via ConfigRegistry.
    try:
        from core.config_registry import get_registry
        reg = get_registry()
        reg.set_secret(secret_name, value)
    except Exception as e:
        return {"ok": False, "error": f"No se pudo guardar: {type(e).__name__}: {e}"}

    # Re-chequear el servicio correspondiente via startup_health.
    try:
        from core import startup_health as _sh2
        result = _sh2.request_missing_api(secret_name, value)
        return {
            "ok": result[0],
            "service_ok": result[0],
            "detail": result[1],
            "secret_name": secret_name,
        }
    except Exception as e:
        return {
            "ok": True,        # Se guardó, sólo no se pudo recheckear
            "service_ok": None,
            "detail": f"Guardado pero re-check falló: {e}",
            "secret_name": secret_name,
        }


# Mapeo: provider_id → secret_name que necesita.
# Usado por api_save_provider para deducir el secret.
PROVIDER_SECRET_MAP: dict[str, str] = {
    "gemini":       "gemini_api_key",
    "openrouter":   "openrouter_api_key",
    "groq":         "groq_api_key",
    # opencode-go / nine-router / ollama son locales, no tienen API key.
}


def api_save_provider(provider_id: str, value: str = "",
                       secret_name: str | None = None) -> dict:
    """POST /api/save_provider — guardado atómico de provider + API key.

    Body JSON:
        {
            "provider_id": "groq",
            "value": "gsk_..."  // opcional si secret_name viene explícito
        }
    o bien:
        {
            "provider_id": "groq",
            "secret_name": "groq_api_key",
            "value": "gsk_..."
        }

    Si el provider_id es local (no requiere API key), value/secret_name son
    opcionales y simplemente marca el wizard como done.

    Returns:
        {"ok": True, "provider_id", "model", "chosen", "service_ok", "detail"}
    """
    if not provider_id or not isinstance(provider_id, str):
        return {"ok": False, "error": "provider_id requerido (string)"}

    # 1) Guardar la API key (si aplica).
    secret_to_save = secret_name or PROVIDER_SECRET_MAP.get(provider_id)
    if secret_to_save and value:
        save_result = api_save_api_key(secret_to_save, value)
        if not save_result.get("ok"):
            return {
                "ok": False,
                "error": f"No se pudo guardar API key: {save_result.get('error')}",
                "provider_id": provider_id,
            }
    elif secret_to_save and not value:
        # Provider que requiere key pero no vino.
        return {
            "ok": False,
            "error": f"provider '{provider_id}' requiere API key (secret: {secret_to_save})",
            "provider_id": provider_id,
            "needs_secret": secret_to_save,
        }

    # 2) Elegir el provider como default_ai_model.
    if not _pw.choose_provider(provider_id):
        return {"ok": False, "error": f"provider_id desconocido: {provider_id}",
                "provider_id": provider_id}

    # 3) Marcar wizard como done.
    _pw.mark_wizard_done()

    return {
        "ok": True,
        "provider_id": provider_id,
        "model": _pw.PROVIDER_TO_DEFAULT_MODEL.get(provider_id),
        "chosen": _pw.get_chosen(),
        "service_ok": True if secret_to_save else None,
    }


def api_missing_apis() -> dict:
    """GET /api/missing — Lista servicios que necesitan API key."""
    return {"ok": True, "missing": _serialize_missing()}


def api_cost_today() -> dict:
    """GET /api/cost/today — Resumen de costos del día para el widget UI."""
    try:
        import importlib.util
        from pathlib import Path
        _base = Path(__file__).resolve().parent.parent
        _handler = _base / "modules" / "cyra-cost-tracker" / "handler.py"
        if not _handler.exists():
            return {"ok": False, "error": "cyra-cost-tracker no disponible"}
        spec = importlib.util.spec_from_file_location(
            "_ct_handler_api", str(_handler))
        _mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_mod)
        summary = _mod.cost_summary_v2(period="today")
        if not isinstance(summary, dict):
            return {"ok": False, "error": "summary no es dict"}
        # Convertir a JSON-friendly (float → string con 6 decimales para
        # evitar problemas de precisión en JS).
        def _money(x):
            return round(float(x or 0), 6)
        return {
            "ok": True,
            "totals": {
                "cost_usd": _money(summary.get("totals", {}).get("cost_usd")),
                "input_tokens": int(summary.get("totals", {}).get("input_tokens") or 0),
                "output_tokens": int(summary.get("totals", {}).get("output_tokens") or 0),
                "calls": int(summary.get("totals", {}).get("calls") or 0),
            },
            "by_model": {
                k: {
                    "cost_usd": _money(v.get("cost_usd") if isinstance(v, dict) else 0),
                    "input_tokens": int(v.get("input_tokens") if isinstance(v, dict) else 0),
                    "output_tokens": int(v.get("output_tokens") if isinstance(v, dict) else 0),
                    "calls": int(v.get("calls") if isinstance(v, dict) else 0),
                }
                for k, v in (summary.get("by_model") or {}).items()
            },
            "by_service": {k: _money(v) for k, v in
                           (summary.get("by_service") or {}).items()},
        }
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def api_full_state() -> dict:
    """GET /api/state — Estado completo para que la UI renderice el wizard."""
    return {
        "ok": True,
        "wizard": {
            "done": _pw.is_wizard_done(),
            "chosen": _pw.get_chosen(),
        },
        "providers": _serialize_providers(),
        "missing": _serialize_missing(),
    }


__all__ = [
    "api_list_providers",
    "api_get_chosen",
    "api_choose",
    "api_save_api_key",
    "api_save_provider",
    "api_missing_apis",
    "api_cost_today",
    "api_full_state",
]
