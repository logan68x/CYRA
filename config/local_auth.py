"""
local_auth.py — Sistema de Autenticación y Registro 100% Local y Licencias para CYRA.

No requiere Firebase, no requiere servidores de terceros, ni conexiones OAuth bloqueadas.
Guarda los usuarios de forma segura en config/users.json (con hashing pbkdf2_sha256).
Maneja las sesiones en config/session.json y asigna licencias (Free / Professional / Premium).
Soporta contraseña por defecto 'cyra2026' con obligación de cambio en el primer inicio.
"""

import json
import hashlib
import hmac
import os
import sys
from pathlib import Path
from datetime import datetime, timezone

BASE_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
USERS_FILE = BASE_DIR / "config" / "users.json"
SESSION_FILE = BASE_DIR / "config" / "session.json"
DEFAULT_PASSWORD = "cyra2026"


def _hash_password(password: str, salt: bytes = None) -> tuple[str, str]:
    """Genera un hash seguro pbkdf2_sha256 para la contraseña."""
    if salt is None:
        salt = os.urandom(16)
    hash_bytes = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100000)
    return hash_bytes.hex(), salt.hex()


def _verify_password(password: str, stored_hash: str, stored_salt: str) -> bool:
    """Verifica una contraseña recibida contra el hash guardado."""
    if not stored_hash or not stored_salt:
        return False
    try:
        salt = bytes.fromhex(stored_salt)
    except ValueError:
        return False
    hash_bytes = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100000)
    return hmac.compare_digest(hash_bytes.hex(), stored_hash)


def _load_users() -> dict:
    if not USERS_FILE.exists():
        return _init_default_users()
    try:
        data = json.loads(USERS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return _init_default_users()


def _save_users(users: dict):
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    USERS_FILE.write_text(json.dumps(users, indent=2, ensure_ascii=False), encoding="utf-8")


def _init_default_users() -> dict:
    """Crea una base vacía; cada persona registra su propia cuenta."""
    default_users = {}
    _save_users(default_users)
    return default_users


def register_user_local(email: str, password: str, name: str = "") -> dict:
    """Crea una cuenta de usuario en la base de datos local."""
    email = email.strip().lower()
    if not email or not password:
        return {"ok": False, "error": "Debes ingresar correo y contraseña."}

    users = _load_users()
    if email in users:
        return {"ok": False, "error": "Ese correo ya está registrado en el sistema."}

    must_change = (password == DEFAULT_PASSWORD)
    pwd_hash, salt = _hash_password(password)
    user_data = {
        "uid": f"usr_{hashlib.md5(email.encode()).hexdigest()[:12]}",
        "email": email,
        "name": name or email.split("@")[0],
        "password_hash": pwd_hash,
        "salt": salt,
        "must_change_password": must_change,
        "plan": "Free",
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    users[email] = user_data
    _save_users(users)

    session_data = {
        "uid": user_data["uid"],
        "email": user_data["email"],
        "name": user_data["name"],
        "plan": "Free",
        "provider": "local",
        "must_change_password": must_change,
    }
    SESSION_FILE.write_text(json.dumps(session_data, indent=2, ensure_ascii=False), encoding="utf-8")

    return {"ok": True, "user": session_data, "must_change_password": must_change}


def login_user_local(email: str, password: str) -> dict:
    """Inicia sesión con credenciales locales.

    Permite ingresar con la contraseña guardada o con 'cyra2026' si es el primer inicio.
    """
    email = email.strip().lower()
    users = _load_users()

    if email not in users:
        return {"ok": False, "error": "No existe una cuenta registrada con ese correo."}

    usr = users[email]
    stored_hash = usr.get("password_hash", "")
    stored_salt = usr.get("salt", "")

    # Verificar contraseña guardada; la por defecto 'cyra2026' solo es válida si el
    # usuario aún debe cambiarla (primer inicio). Una vez cambiada, deja de funcionar.
    valid = _verify_password(password, stored_hash, stored_salt)
    if not valid and password == DEFAULT_PASSWORD and usr.get("must_change_password", False):
        valid = True

    if not valid:
        return {"ok": False, "error": "Contraseña incorrecta."}

    must_change = bool(usr.get("must_change_password", False)) or (password == DEFAULT_PASSWORD)

    from config.plans import normalize_plan
    session_data = {
        "uid": usr["uid"],
        "email": usr["email"],
        "name": usr["name"],
        "plan": normalize_plan(usr.get("plan", "Free")),
        "provider": "local",
        "must_change_password": must_change,
    }
    SESSION_FILE.write_text(json.dumps(session_data, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "ok": True,
        "user": session_data,
        "must_change_password": must_change,
    }


def change_password_local(email: str, old_password: str, new_password: str) -> dict:
    """Cambia la contraseña del usuario y desactiva la bandera must_change_password."""
    email = email.strip().lower()
    new_password = new_password.strip()

    if not new_password or len(new_password) < 4:
        return {"ok": False, "error": "La nueva contraseña debe tener al menos 4 caracteres."}

    if new_password == DEFAULT_PASSWORD:
        return {"ok": False, "error": "Debes elegir una contraseña distinta a la por defecto (cyra2026)."}

    users = _load_users()
    if email not in users:
        return {"ok": False, "error": "Usuario no encontrado."}

    usr = users[email]
    stored_hash = usr.get("password_hash", "")
    stored_salt = usr.get("salt", "")

    # Verificar contraseña anterior; la por defecto 'cyra2026' solo vale si aún no se cambió
    valid = _verify_password(old_password, stored_hash, stored_salt)
    if not valid and old_password == DEFAULT_PASSWORD and usr.get("must_change_password", False):
        valid = True

    if not valid:
        return {"ok": False, "error": "La contraseña actual no es correcta."}

    # Actualizar hash
    new_hash, new_salt = _hash_password(new_password)
    usr["password_hash"] = new_hash
    usr["salt"] = new_salt
    usr["must_change_password"] = False

    users[email] = usr
    _save_users(users)

    # Actualizar sesión activa
    if SESSION_FILE.exists():
        try:
            sess = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
            sess["must_change_password"] = False
            SESSION_FILE.write_text(json.dumps(sess, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    print(f"[AUTH] Contraseña modificada exitosamente para {email}.")
    return {"ok": True, "message": "Contraseña modificada correctamente."}
