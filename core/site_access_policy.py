"""Authorized-site allowlist and Windows Credential Manager storage."""
from __future__ import annotations

import ctypes
import json
from ctypes import wintypes
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent
CAPABILITY_FILE = BASE_DIR / "config" / "capability_routing.json"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2


class CREDENTIALW(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
        ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
        ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
        ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
        ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


def normalize_domain(value: str) -> str:
    value = str(value or "").strip().lower()
    parsed = urlparse(value if "://" in value else "https://" + value)
    return (parsed.hostname or "").strip(".")


def save_site_credential(domain: str, username: str, password: str) -> dict:
    domain = normalize_domain(domain)
    if not domain or not username or not password:
        return {"ok": False, "error": "Dominio, usuario y contraseña son obligatorios."}
    encoded = password.encode("utf-16-le")
    blob = (ctypes.c_ubyte * len(encoded)).from_buffer_copy(encoded)
    credential = CREDENTIALW()
    credential.Type = CRED_TYPE_GENERIC
    credential.TargetName = f"CYRA/site/{domain}"
    credential.Comment = "Credencial de sitio autorizada por el usuario para CYRA"
    credential.CredentialBlobSize = len(encoded)
    credential.CredentialBlob = ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte))
    credential.Persist = CRED_PERSIST_LOCAL_MACHINE
    credential.UserName = username
    if not ctypes.windll.advapi32.CredWriteW(ctypes.byref(credential), 0):
        return {"ok": False, "error": f"Windows Credential Manager rechazó la credencial ({ctypes.get_last_error()})."}
    _add_allowed_domain(domain)
    return {"ok": True, "domain": domain, "username": username, "password_stored": True}


def delete_site_credential(domain: str) -> dict:
    domain = normalize_domain(domain)
    ok = bool(ctypes.windll.advapi32.CredDeleteW(f"CYRA/site/{domain}", CRED_TYPE_GENERIC, 0))
    return {"ok": ok, "domain": domain}


def _add_allowed_domain(domain: str) -> None:
    try:
        data = json.loads(CAPABILITY_FILE.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    browser = data.setdefault("browser", {})
    domains = {normalize_domain(item) for item in browser.get("allowed_domains", [])}
    domains.add(domain)
    browser["allowed_domains"] = sorted(item for item in domains if item)
    browser["authenticated_sites"] = True
    CAPABILITY_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def site_access_status() -> dict:
    try:
        data = json.loads(CAPABILITY_FILE.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    browser = data.get("browser", {})
    return {
        "ok": True,
        "enabled": bool(browser.get("authenticated_sites")),
        "allowed_domains": browser.get("allowed_domains", []),
        "credentials_storage": "windows_credential_manager",
        "approval_required_for": browser.get("approval_required_for", []),
    }
