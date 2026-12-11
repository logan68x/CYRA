"""Verificación del plan contra el proyecto externo configurado por el dueño.

El plan (Free / Premium / Lifetime) vive en Firestore en el documento
`users/{uid}` (campo `plan`). Como el usuario puede cambiar de plan en
cualquier momento (compra, expiración, cambio manual de rol), la app debe
volver a consultarlo en CADA arranque — sin importar si inició sesión con
correo/contraseña (webview) o con Google/GitHub (navegador del sistema).

Este módulo usa la API REST de Firebase con el `refreshToken` guardado en la
sesión local para:
  1. Canjear el refresh token por un idToken válido (Secure Token API).
  2. Leer el documento del usuario en Firestore (REST) con ese idToken.
  3. Devolver el plan real.

No requiere el SDK de firebase-admin ni credenciales de servicio: usa la misma
apiKey pública del proyecto y el refresh token del propio usuario.
"""
from __future__ import annotations

import os

from config.auth_config import load_auth_config, validate_auth_config

# Timeout corto para no bloquear el arranque si no hay red.
_TIMEOUT = 8
_PORTAL_URL = os.getenv("CYRA_PORTAL_URL", "https://cyra.com.ar").rstrip("/")


def _read_portal_plan(id_token: str) -> dict | None:
    """Lee la licencia comercial de MySQL a través del portal de CYRA."""
    import requests
    try:
        response = requests.post(
            f"{_PORTAL_URL}/api/desktop-plan.php",
            headers={"Authorization": f"Bearer {id_token}", "Accept": "application/json"},
            timeout=_TIMEOUT,
        )
        if response.status_code != 200:
            return None
        payload = response.json()
        return payload if payload.get("ok") and payload.get("plan") else None
    except Exception:
        return None


def _refresh_id_token(refresh_token: str, api_key: str) -> tuple[str | None, str | None]:
    """Canjea un refreshToken por (idToken, refreshToken_nuevo).

    El refresh token de Firebase puede rotar, así que devolvemos el nuevo para
    guardarlo. Devuelve (None, None) si falla.
    """
    import requests

    try:
        resp = requests.post(
            f"https://securetoken.googleapis.com/v1/token?key={api_key}",
            data={"grant_type": "refresh_token", "refresh_token": refresh_token},
            timeout=_TIMEOUT,
        )
        if resp.status_code != 200:
            print(f"[PLAN] No se pudo refrescar el token (HTTP {resp.status_code}).")
            return None, None
        data = resp.json()
        return data.get("id_token"), data.get("refresh_token")
    except Exception as e:
        print(f"[PLAN] Error refrescando token: {e}")
        return None, None


def _read_user_doc(uid: str, id_token: str, project_id: str) -> dict | None:
    """Lee el documento users/{uid} vía REST y devuelve los campos ya
    "desenvueltos" (plan, nextRenewal, billingCycle). None si falla.

    Firestore REST envuelve cada valor por tipo, p. ej.
    {"stringValue": "Premium"} o {"timestampValue": "2026-08-07T00:02:29Z"}.
    """
    import requests

    try:
        url = (
            "https://firestore.googleapis.com/v1/projects/"
            f"{project_id}/databases/(default)/documents/users/{uid}"
        )
        resp = requests.get(
            url,
            headers={"Authorization": f"Bearer {id_token}"},
            timeout=_TIMEOUT,
        )
        if resp.status_code != 200:
            print(f"[PLAN] No se pudo leer Firestore (HTTP {resp.status_code}).")
            return None
        doc = resp.json()
        fields = doc.get("fields", {}) or {}

        def _val(name: str):
            f = fields.get(name, {}) or {}
            # Tomar el primer valor sea cual sea su tipo (string/timestamp/int...).
            for _tipo, valor in f.items():
                return valor
            return None

        return {
            "plan": _val("plan"),
            "nextRenewal": _val("nextRenewal"),
            "billingCycle": _val("billingCycle"),
        }
    except Exception as e:
        print(f"[PLAN] Error leyendo Firestore: {e}")
        return None


def fetch_plan(uid: str, refresh_token: str) -> dict:
    """Obtiene el plan real del usuario desde Firestore.

    Devuelve:
      {"ok": True, "plan": "<plan>", "refresh_token": "<nuevo o el mismo>"}
      {"ok": False, "error": "<motivo>"}  si no se pudo verificar (sin red,
      token inválido, etc.). En ese caso el llamador debe conservar el plan
      cacheado y NO bloquear el arranque.
    """
    if not uid or not refresh_token:
        return {"ok": False, "error": "Falta uid o refresh_token."}

    config = load_auth_config()
    configured, config_error = validate_auth_config(config)
    if not configured:
        return {"ok": False, "error": config_error, "requires_configuration": True}

    id_token, new_refresh = _refresh_id_token(refresh_token, config["apiKey"])
    if not id_token:
        return {"ok": False, "error": "No se pudo obtener un idToken válido."}

    portal = _read_portal_plan(id_token)
    if portal:
        return {
            "ok": True,
            "plan": portal.get("plan") or "Free",
            "next_renewal": portal.get("next_renewal"),
            "billing_cycle": portal.get("billing_cycle"),
            "modules": list(portal.get("modules") or []),
            "module_features": list(portal.get("module_features") or []),
            "refresh_token": new_refresh or refresh_token,
            "source": "cyra.com.ar",
        }

    # Compatibilidad durante la transición: si el portal aún no responde,
    # conservar la lectura anterior de Firestore.
    doc = _read_user_doc(uid, id_token, config["projectId"])
    if doc is None or doc.get("plan") is None:
        return {"ok": False, "error": "No se pudo leer el plan en Firestore."}

    return {
        "ok": True,
        "plan": doc.get("plan") or "Free",
        # Fecha de renovación/vencimiento (ISO 8601) y ciclo de facturación.
        "next_renewal": doc.get("nextRenewal"),
        "billing_cycle": doc.get("billingCycle"),
        # Firebase puede rotar el refresh token; devolvemos el vigente.
        "refresh_token": new_refresh or refresh_token,
    }
