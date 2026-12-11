"""Cuentas de correo externas para CYRA (IMAP/SMTP + DPAPI en Windows)."""
from __future__ import annotations

import base64
import ctypes
import imaplib
import json
import smtplib
import ssl
import sys
from ctypes import wintypes
from email.header import decode_header, make_header
from email.parser import BytesParser
from email.policy import default
from pathlib import Path


BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config" / "mail_accounts.json"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


if hasattr(ctypes, "windll"):
    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32
    _crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(_DATA_BLOB),
    ]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p


def _blob(raw: bytes):
    buffer = ctypes.create_string_buffer(raw)
    return _DATA_BLOB(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte))), buffer


def _protect(secret: str) -> str:
    """Cifra para el usuario actual de Windows; nunca persiste texto plano."""
    if not secret:
        return ""
    if not hasattr(ctypes, "windll"):
        raise RuntimeError("El guardado seguro de credenciales requiere Windows.")
    source, keepalive = _blob(secret.encode("utf-8"))
    target = _DATA_BLOB()
    ok = _crypt32.CryptProtectData(
        ctypes.byref(source), "CYRA Mail", None, None, None, 0x01,
        ctypes.byref(target),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        raw = ctypes.string_at(target.pbData, target.cbData)
        return base64.b64encode(raw).decode("ascii")
    finally:
        _kernel32.LocalFree(target.pbData)
        del keepalive


def _unprotect(token: str) -> str:
    if not token:
        return ""
    source, keepalive = _blob(base64.b64decode(token))
    target = _DATA_BLOB()
    ok = _crypt32.CryptUnprotectData(
        ctypes.byref(source), None, None, None, None, 0x01,
        ctypes.byref(target),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(target.pbData, target.cbData).decode("utf-8")
    finally:
        _kernel32.LocalFree(target.pbData)
        del keepalive


def _load() -> list[dict]:
    try:
        value = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return value if isinstance(value, list) else []
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _save(accounts: list[dict]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(accounts, ensure_ascii=False, indent=2), encoding="utf-8")


def public_accounts() -> list[dict]:
    return [
        {k: v for k, v in item.items() if k != "password_dpapi"}
        | {"has_password": bool(item.get("password_dpapi"))}
        for item in _load()
    ]


def save_account(data: dict) -> dict:
    email = str(data.get("email", "")).strip().lower()
    if "@" not in email:
        raise ValueError("Ingresá una dirección de correo válida.")
    provider = str(data.get("provider", "custom")).strip().lower()
    defaults = {
        "outlook": ("outlook.office365.com", 993, "smtp-mail.outlook.com", 587),
        "custom": ("", 993, "", 587),
    }
    d_imap, d_ip, d_smtp, d_sp = defaults.get(provider, defaults["custom"])
    accounts = _load()
    old = next((a for a in accounts if a.get("email") == email), {})
    password = str(data.get("password", ""))
    account = {
        "email": email,
        "provider": provider,
        "display_name": str(data.get("display_name", "")).strip() or email,
        "imap_host": str(data.get("imap_host", d_imap)).strip() or d_imap,
        "imap_port": int(data.get("imap_port") or d_ip),
        "smtp_host": str(data.get("smtp_host", d_smtp)).strip() or d_smtp,
        "smtp_port": int(data.get("smtp_port") or d_sp),
        "password_dpapi": _protect(password) if password else old.get("password_dpapi", ""),
    }
    if not account["imap_host"] or not account["smtp_host"]:
        raise ValueError("Completá los servidores IMAP y SMTP.")
    accounts = [a for a in accounts if a.get("email") != email]
    accounts.append(account)
    _save(accounts)
    return {k: v for k, v in account.items() if k != "password_dpapi"}


def delete_account(email: str) -> bool:
    accounts = _load()
    filtered = [a for a in accounts if a.get("email") != str(email).lower()]
    if len(filtered) == len(accounts):
        return False
    _save(filtered)
    return True


def _account(email: str) -> dict:
    item = next((a for a in _load() if a.get("email") == str(email).lower()), None)
    if not item:
        raise ValueError("La cuenta no está configurada.")
    if not item.get("password_dpapi"):
        raise ValueError("La cuenta no tiene una credencial guardada.")
    return item


def _friendly_login_error(exc: Exception) -> str:
    msg = str(exc).lower()
    if "application-specific password" in msg or "app password" in msg:
        return ("Google requiere una contraseña de aplicación para esta cuenta "
                "(verificación en dos pasos activa). Creala en "
                "https://myaccount.google.com/apppasswords y usala en lugar de tu contraseña.")
    if "invalid credentials" in msg or "authentication failed" in msg:
        return "Credenciales incorrectas. Verificá el correo y la contraseña (o la contraseña de aplicación)."
    return str(exc)


def test_account(email: str) -> dict:
    account = _account(email)
    password = _unprotect(account["password_dpapi"])
    context = ssl.create_default_context()
    with imaplib.IMAP4_SSL(account["imap_host"], int(account["imap_port"]), ssl_context=context, timeout=15) as client:
        try:
            client.login(account["email"], password)
        except Exception as exc:
            raise RuntimeError(_friendly_login_error(exc)) from exc
        status, data = client.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("No fue posible abrir la bandeja principal.")
        count = int(data[0] or 0)
    return {"ok": True, "messages": count}


def recent_unread(email: str, limit: int = 5) -> list[dict]:
    account = _account(email)
    password = _unprotect(account["password_dpapi"])
    results: list[dict] = []
    with imaplib.IMAP4_SSL(account["imap_host"], int(account["imap_port"]), ssl_context=ssl.create_default_context(), timeout=20) as client:
        try:
            client.login(account["email"], password)
        except Exception as exc:
            raise RuntimeError(_friendly_login_error(exc)) from exc
        client.select("INBOX", readonly=True)
        status, data = client.search(None, "UNSEEN")
        ids = (data[0] or b"").split()[-max(1, min(int(limit), 20)):]
        for message_id in reversed(ids):
            status, payload = client.fetch(message_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
            if status != "OK" or not payload or not isinstance(payload[0], tuple):
                continue
            msg = BytesParser(policy=default).parsebytes(payload[0][1])
            results.append({
                "from": str(make_header(decode_header(msg.get("From", "")))),
                "subject": str(make_header(decode_header(msg.get("Subject", "Sin asunto")))),
                "date": str(msg.get("Date", "")),
            })
    return results
