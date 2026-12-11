"""Acerca de CYRA: identidad, términos, reportes (Sello) y estado de licencia.

La base de datos central está PENDIENTE DE IMPLEMENTAR. Mientras tanto:
  - La identidad se resuelve localmente desde session.json / users.json (datos
    de la descarga e instalación) y license.json (licencia insertada en
    Configuración).
  - Los reportes de contacto se sellan y persisten en config/reportes.json,
    listos para migrar a la base de datos central cuando exista.
  - La aceptación de términos vive en config/terms.json.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"

REPORTES_PATH = CONFIG_DIR / "reportes.json"
TERMS_PATH = CONFIG_DIR / "terms.json"

TERMS_VERSION = "1.0"

# Costo de licencias (referencia local; la base de datos central será la
# fuente oficial cuando esté implementada).
PRICING = {
    "Free": {"title": "Gratuita", "price": "$0", "cycle": "sin costo"},
    "Professional": {"title": "Profesional", "price": "USD 9,99", "cycle": "por mes"},
    "Enterprise": {"title": "Empresa", "price": "USD 24,99", "cycle": "por mes"},
}

LICENCIA_MSG_RECHAZO = "hay un problema con su Licencia, lamentamos no recibir su mensaje."


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=4, ensure_ascii=False), encoding="utf-8")


def identity() -> dict:
    """Identidad del usuario definida en la descarga e instalación.

    Identificado = sesión local con uid/nombre + licencia presente y verificada
    (o cuenta de instalación registrada en users.json).
    """
    session = _read_json(CONFIG_DIR / "session.json")
    license_data = _read_json(CONFIG_DIR / "license.json")
    users = _read_json(CONFIG_DIR / "users.json")

    uid = str(session.get("uid") or "").strip()
    name = str(session.get("name") or "").strip()
    email = str(session.get("email") or "").strip()
    plan = str(license_data.get("plan") or session.get("plan") or "Free")
    verified = bool(license_data.get("verified"))
    expires_at = str(license_data.get("expires_at") or session.get("nextRenewal") or "").strip()

    installed_account = bool(email and (email in users) if isinstance(users, dict) else False)
    identified = bool(uid and name) and (verified or installed_account)

    return {
        "ok": True,
        "identified": identified,
        "name": name,
        "email": email,
        "uid": uid,
        "license_plan": plan,
        "license_verified": verified,
        "license_expires_at": expires_at or None,
        "db_state": "pendiente",
    }


def submit_report(tipo: str = "", asunto: str = "", mensaje: str = "") -> dict:
    """Registra una sugerencia, mejora o reporte de error como un Sello.

    Solo se reciben mensajes de usuarios identificados con su licencia. Si la
    identidad no puede comprobarse, el mensaje NO se recibe y se informa el
    motivo exacto.
    """
    ident = identity()
    if not ident.get("identified"):
        return {"ok": False, "error": LICENCIA_MSG_RECHAZO}

    tipo = str(tipo or "").strip().lower()
    tipo_valido = {"sugerencia", "mejora", "error"}
    if tipo not in tipo_valido:
        return {"ok": False, "error": "Indicá el tipo de reporte (sugerencia, mejora o error)."}
    asunto = str(asunto or "").strip()
    mensaje = str(mensaje or "").strip()
    if len(asunto) < 4:
        return {"ok": False, "error": "Escribí un asunto breve para el reporte."}
    if len(mensaje) < 10:
        return {"ok": False, "error": "Escribí una descripción con al menos 10 caracteres."}

    data = _read_json(REPORTES_PATH)
    reportes = data.get("reportes") if isinstance(data.get("reportes"), list) else []
    sello = {
        "id": str(uuid.uuid4())[:8].upper(),
        "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "nombre": ident.get("name") or "",
        "email": ident.get("email") or "",
        "licencia": ident.get("license_plan") or "",
        "licencia_verificada": ident.get("license_verified") or False,
        "tipo": tipo,
        "asunto": asunto,
        "mensaje": re.sub(r"\s+", " ", mensaje).strip(),
    }
    reportes.append(sello)
    _write_json(REPORTES_PATH, {"reportes": reportes})

    return {
        "ok": True,
        "sello_id": sello["id"],
        "mensaje": f"Reporte recibido y sellado ({sello['id']}). ¡Gracias, {ident.get('name') or 'usuario'}!",
    }


def license_info() -> dict:
    """Estado de la licencia: plan, vencimiento, costo y actualizaciones.

    La base de datos central (pendiente) será la encargada de autenticar al
    usuario, mostrar actualizaciones a descargar, el costo de las licencias y
    el vencimiento de la licencia actual.
    """
    ident = identity()
    try:
        from config.license_manager import status as license_status
        state = license_status()
    except Exception:
        state = {}

    plan = ident.get("license_plan") or state.get("plan") or "Free"
    session_plan = str(_read_json(CONFIG_DIR / "session.json").get("plan") or "").strip()
    vencimiento = ident.get("license_expires_at")
    if not vencimiento:
        vencimiento = state.get("expires_at") or state.get("nextRenewal") or ""

    actualizaciones = []
    try:
        features = _read_json(CONFIG_DIR / "new_features.json")
        pendientes = features.get("pending") if isinstance(features.get("pending"), list) else []
        for item in pendientes:
            actualizaciones.append({
                "id": str(item.get("id") or ""),
                "version": str(item.get("version") or ""),
                "title": str(item.get("title") or ""),
                "description": str(item.get("description") or ""),
            })
    except Exception:
        pass
    if state.get("update_required"):
        actualizaciones.append({
            "id": "paquete_" + str(state.get("target_package") or ""),
            "version": "",
            "title": f"Actualizar al paquete {state.get('target_package')}",
            "description": "El paquete instalado puede elevarse a la edición de su licencia mediante el canal de actualización.",
        })

    return {
        "ok": True,
        "identified": ident.get("identified"),
        "name": ident.get("name") or "",
        "email": ident.get("email") or "",
        "plan": plan,
        "session_plan": session_plan or None,
        "edition_label": state.get("edition_label") or f"CYRA {plan}",
        "version": state.get("version") or "",
        "verified": ident.get("license_verified"),
        "expires_at": vencimiento or None,
        "pricing": PRICING,
        "updates": actualizaciones,
        "db_state": "pendiente",
    }


def terms_status() -> dict:
    data = _read_json(TERMS_PATH)
    return {
        "ok": True,
        "accepted": bool(data.get("accepted")),
        "accepted_at": data.get("accepted_at") or None,
        "version": str(data.get("version") or TERMS_VERSION),
        "current_version": TERMS_VERSION,
    }


def accept_terms(version: str = "") -> dict:
    data = {
        "accepted": True,
        "accepted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "version": str(version or TERMS_VERSION),
    }
    _write_json(TERMS_PATH, data)
    return {"ok": True, **data}