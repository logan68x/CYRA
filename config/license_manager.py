"""Licencias locales verificables y selección de paquete para CYRA.

Las claves de pago son tokens Ed25519. La aplicación contiene únicamente la
clave pública; la clave privada debe permanecer fuera del instalador.
"""
from __future__ import annotations

import base64
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
PUBLIC_KEY_PATH = CONFIG_DIR / "license_public_key.pem"
PACKAGE_MANIFEST_PATH = CONFIG_DIR / "package_manifest.json"
LICENSE_PATH = ((Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CYRA") if getattr(sys, "frozen", False) else CONFIG_DIR) / "license.json"
PLAN_ORDER = {"Free": 0, "Professional": 1, "Enterprise": 2}
SOURCE_EDITION_ENV = "CYRA_EDITION_OVERRIDE"


def normalize_plan(value: str | None) -> str:
    aliases = {
        "free": "Free", "gratuita": "Free", "gratuito": "Free",
        "professional": "Professional", "profesional": "Professional", "pro": "Professional",
        "enterprise": "Enterprise", "empresa": "Enterprise", "business": "Enterprise",
        "premium": "Enterprise", "lifetime": "Enterprise", "premium de por vida": "Enterprise",
    }
    return aliases.get(str(value or "").strip().lower(), "Free")


def package_manifest() -> dict:
    try:
        data = json.loads(PACKAGE_MANIFEST_PATH.read_text(encoding="utf-8"))
        has_manifest = True
    except Exception:
        data = {"package": "CYRA Development Full", "base_plan": "Enterprise", "version": "2.0.2"}
        has_manifest = False
    if getattr(sys, "frozen", False):
        # El manifiesto empaquetado es la fuente de verdad del plan. El nombre del
        # ejecutable solo se usa como último recurso si el manifiesto no existe.
        if not has_manifest:
            executable = Path(sys.executable).stem.lower()
            if "professional" in executable:
                data.update({"package": "CYRA Professional", "base_plan": "Professional"})
            elif "enterprise" in executable or "premium" in executable:
                data.update({"package": "CYRA Empresa", "base_plan": "Enterprise"})
            elif "free" in executable:
                data.update({"package": "CYRA Free", "base_plan": "Free"})
    else:
        # La vista Free es temporal y exclusiva del código fuente. Los
        # ejecutables compilados ignoran el entorno para que un paquete Free
        # no pueda desbloquearse modificando una variable del sistema.
        source_override = str(os.environ.get(SOURCE_EDITION_ENV) or "").strip()
        if source_override:
            plan = normalize_plan(source_override)
            package_name = {
                "Free": "CYRA Free (vista previa)",
                "Professional": "CYRA Professional (vista previa)",
                "Enterprise": "CYRA Development Full",
            }[plan]
            data.update({"package": package_name, "base_plan": plan})
    data["base_plan"] = normalize_plan(data.get("base_plan"))
    return data


def installed_plan() -> str:
    """Plan que este ejecutable puede habilitar realmente.

    Una licencia superior puede quedar registrada para descargar la edición
    correspondiente, pero nunca desbloquea controles dentro de un paquete
    Free o Professional más limitado.
    """
    return normalize_plan(package_manifest().get("base_plan"))


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _public_key_bytes() -> bytes:
    # El override por entorno es exclusivo del modo desarrollo (fuente). En un
    # ejecutable empaquetado se usa siempre la clave pública comercial embebida,
    # de modo que nadie pueda firmar una licencia con una clave propia.
    if not getattr(sys, "frozen", False):
        env_value = os.environ.get("CYRA_LICENSE_PUBLIC_KEY", "").strip()
        if env_value:
            return env_value.replace("\\n", "\n").encode("utf-8")
    if PUBLIC_KEY_PATH.exists():
        return PUBLIC_KEY_PATH.read_bytes()
    raise RuntimeError("El verificador de licencias todavía no tiene instalada la clave pública comercial.")


def verify_license(token: str, identity: str = "") -> dict:
    parts = str(token or "").strip().split(".")
    if len(parts) != 3 or parts[0] != "CYRA1":
        raise ValueError("Formato de clave no reconocido.")
    payload_bytes = _b64decode(parts[1])
    signature = _b64decode(parts[2])
    try:
        from cryptography.hazmat.primitives import serialization
        public_key = serialization.load_pem_public_key(_public_key_bytes())
        public_key.verify(signature, payload_bytes)
    except ImportError as exc:
        raise RuntimeError("Falta el componente criptográfico para validar la licencia.") from exc
    except Exception as exc:
        if isinstance(exc, RuntimeError):
            raise
        raise ValueError("La firma de la licencia no es válida.") from exc

    payload = json.loads(payload_bytes.decode("utf-8"))
    plan = normalize_plan(payload.get("plan"))
    if plan == "Free":
        raise ValueError("Una clave comercial debe corresponder a Profesional o Empresa.")
    licensed_to = str(payload.get("identity") or "").strip().lower()
    if licensed_to and identity and licensed_to != str(identity).strip().lower():
        raise ValueError("La clave pertenece a otra cuenta.")
    expires = str(payload.get("expires_at") or "").strip()
    if expires:
        expiry = datetime.fromisoformat(expires.replace("Z", "+00:00"))
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry <= datetime.now(timezone.utc):
            raise ValueError("La licencia está vencida.")
    return {**payload, "plan": plan, "verified": True}


def status(session: dict | None = None) -> dict:
    manifest = package_manifest()
    current = installed_plan()
    session = session or {}
    stored = {}
    try:
        stored = json.loads(LICENSE_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass

    # Re-verificar la firma en cada consulta: un archivo local editable no debe
    # bastar para dar por verificada una licencia de pago.
    licensed = normalize_plan(session.get("plan") or manifest.get("base_plan"))
    verified = bool(stored.get("verified")) and normalize_plan(stored.get("plan")) == "Free"
    stored_token = str(stored.get("token") or "").strip()
    if stored_token:
        try:
            identity = session.get("email") or session.get("uid") or ""
            licensed = verify_license(stored_token, identity)["plan"]
            verified = True
        except Exception:
            verified = False
    return {
        "ok": True, "plan": current, "licensed_plan": licensed,
        "edition_label": "CYRA Completa" if current == "Enterprise" else f"CYRA {current}",
        "preview": (not getattr(sys, "frozen", False)) and bool(os.environ.get(SOURCE_EDITION_ENV)),
        "package": manifest.get("package", "Development"),
        "version": manifest.get("version", "2.0.0"), "verified": verified,
        "ads_enabled": current == "Free", "update_required": PLAN_ORDER[licensed] > PLAN_ORDER[current],
        "target_package": licensed if PLAN_ORDER[licensed] > PLAN_ORDER[current] else current,
    }


def activate(token: str, requested_plan: str, session: dict) -> dict:
    requested = normalize_plan(requested_plan)
    if requested == "Free":
        entitlement = {"plan": "Free", "verified": True, "source": "local-selection"}
    else:
        identity = session.get("email") or session.get("uid") or ""
        entitlement = verify_license(token, identity)
        if entitlement["plan"] != requested:
            raise ValueError(f"La clave corresponde al plan {entitlement['plan']}, no a {requested}.")
        # Conservar el token firmado para poder re-verificar la licencia en cada arranque.
        entitlement["token"] = token
    LICENSE_PATH.parent.mkdir(parents=True, exist_ok=True)
    LICENSE_PATH.write_text(json.dumps(entitlement, indent=2, ensure_ascii=False), encoding="utf-8")
    from config.session import update_plan
    updated = update_plan(entitlement["plan"])
    result = status(updated if isinstance(updated, dict) else session)
    result["message"] = "Licencia validada." if requested != "Free" else "Edición Gratuita seleccionada."
    return result
