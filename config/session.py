"""Manejo de la sesión local de CYRA.

Guarda localmente los datos mínimos del acceso local o externo. Esto permite:
  - Recordar la sesión entre reinicios de la app (single sign-on local).
  - Recordar el último plan verificado para habilitar
    o bloquear funciones en la barra lateral.

El estado se guarda en config/session.json. No se guardan contraseñas.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


SESSION_PATH = _base_dir() / "config" / "session.json"


def load_session() -> dict | None:
    """Devuelve la sesión guardada o None si no hay ninguna."""
    try:
        if SESSION_PATH.exists():
            data = json.loads(SESSION_PATH.read_text(encoding="utf-8"))
            if data and data.get("uid"):
                from config.plans import normalize_plan
                normalized = normalize_plan(data.get("plan"))
                if data.get("plan") != normalized:
                    data["plan"] = normalized
                    SESSION_PATH.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")
                return data
    except Exception:
        pass
    return None


def save_session(user: dict) -> dict:
    """Guarda la sesión del usuario. `user` debe incluir al menos uid.

    Campos esperados: uid, email, name, photoURL, plan, provider.
    """
    try:
        SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "uid": user.get("uid", ""),
            "email": user.get("email", ""),
            "name": user.get("name", "") or user.get("displayName", ""),
            "photoURL": user.get("photoURL", ""),
            "plan": user.get("plan", "Free"),
            "provider": user.get("provider", "password"),
            # Token externo opcional para re-verificar el plan del usuario.
            "refreshToken": user.get("refreshToken", "") or user.get("refresh_token", ""),
            # Fecha de vencimiento/renovación del plan y ciclo de facturación.
            "nextRenewal": user.get("nextRenewal", "") or user.get("next_renewal", ""),
            "billingCycle": user.get("billingCycle", "") or user.get("billing_cycle", ""),
            # Módulos comerciales autorizados por cyra.com.ar. Se guardan sólo
            # identificadores y features, nunca precios ni datos de pago.
            "modules": list(user.get("modules") or []),
            "moduleFeatures": list(user.get("moduleFeatures") or user.get("module_features") or []),
        }
        SESSION_PATH.write_text(
            json.dumps(payload, indent=4, ensure_ascii=False), encoding="utf-8"
        )
        return payload
    except Exception as e:
        return {"error": str(e)}


def update_plan(
    plan: str,
    refresh_token: str | None = None,
    next_renewal: str | None = None,
    billing_cycle: str | None = None,
    modules: list[str] | None = None,
    module_features: list[str] | None = None,
) -> dict:
    """Actualiza el plan (y datos asociados) de la sesión local.

    Se usa al arrancar la app para sincronizar el plan con Firestore, por si
    el usuario cambió de Free/Premium/Lifetime o su fecha de renovación desde
    la última vez. Devuelve la sesión actualizada, o {"error": ...} si no hay.
    """
    try:
        sess = load_session()
        if not sess:
            return {"error": "No hay sesión activa."}
        from config.plans import normalize_plan
        sess["plan"] = normalize_plan(plan)
        # Firebase puede rotar el refresh token: si nos dan uno nuevo, lo guardamos.
        if refresh_token:
            sess["refreshToken"] = refresh_token
        # La fecha de renovación se refresca siempre (aunque venga vacía, para
        # reflejar planes Lifetime que no tienen vencimiento).
        if next_renewal is not None:
            sess["nextRenewal"] = next_renewal
        if billing_cycle is not None:
            sess["billingCycle"] = billing_cycle
        if modules is not None:
            sess["modules"] = list(modules)
        if module_features is not None:
            sess["moduleFeatures"] = list(module_features)
        SESSION_PATH.write_text(
            json.dumps(sess, indent=4, ensure_ascii=False), encoding="utf-8"
        )
        return sess
    except Exception as e:
        return {"error": str(e)}


def clear_session() -> bool:
    """Cierra la sesión eliminando el archivo local."""
    try:
        if SESSION_PATH.exists():
            SESSION_PATH.unlink()
        return True
    except Exception:
        return False


def is_logged_in() -> bool:
    return load_session() is not None
