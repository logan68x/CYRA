"""Configuración de autenticación externa propiedad de la instalación de CYRA.

No contiene proyectos, claves ni identidades predeterminadas. La configuración
se carga desde ``config/auth_config.json`` o desde variables de entorno.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path


CONFIG_FILE = Path(__file__).resolve().parent / "auth_config.json"

_FIELDS = (
    "apiKey",
    "authDomain",
    "projectId",
    "storageBucket",
    "messagingSenderId",
    "appId",
    "measurementId",
)

_ENV_NAMES = {
    "apiKey": "CYRA_FIREBASE_API_KEY",
    "authDomain": "CYRA_FIREBASE_AUTH_DOMAIN",
    "projectId": "CYRA_FIREBASE_PROJECT_ID",
    "storageBucket": "CYRA_FIREBASE_STORAGE_BUCKET",
    "messagingSenderId": "CYRA_FIREBASE_MESSAGING_SENDER_ID",
    "appId": "CYRA_FIREBASE_APP_ID",
    "measurementId": "CYRA_FIREBASE_MEASUREMENT_ID",
}

PORTAL_URL = os.getenv("CYRA_PORTAL_URL", "https://cyra.com.ar").rstrip("/")


def _remote_auth_config() -> dict:
    """Obtiene sólo los identificadores públicos de Firebase desde el portal."""
    if not getattr(sys, "frozen", False) and os.getenv("CYRA_ALLOW_REMOTE_AUTH_CONFIG") != "1":
        return {}
    try:
        request = urllib.request.Request(
            f"{PORTAL_URL}/api/firebase-config.php",
            headers={"Accept": "application/json", "User-Agent": "CYRA-Desktop/2"},
        )
        with urllib.request.urlopen(request, timeout=6) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("ok") and payload.get("configured") and isinstance(payload.get("firebase"), dict):
            return payload["firebase"]
    except Exception:
        pass
    return {}


def load_auth_config() -> dict:
    """Devuelve la configuración externa sin inventar valores predeterminados."""
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            loaded = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded.get("firebase", loaded)
        except (OSError, json.JSONDecodeError):
            data = {}

    config = {}
    for field in _FIELDS:
        env_value = os.getenv(_ENV_NAMES[field], "").strip()
        config[field] = env_value or str(data.get(field, "") or "").strip()
    if not all(config.get(name) for name in ("apiKey", "authDomain", "projectId", "appId")):
        remote = _remote_auth_config()
        for field in _FIELDS:
            if not config.get(field):
                config[field] = str(remote.get(field, "") or "").strip()
    return config


def validate_auth_config(config: dict | None = None) -> tuple[bool, str]:
    """Comprueba los datos mínimos antes de abrir un acceso externo."""
    config = config or load_auth_config()
    missing = [name for name in ("apiKey", "authDomain", "projectId", "appId") if not config.get(name)]
    if missing:
        return False, (
            "El acceso con Google/GitHub todavía no está configurado para esta "
            "instalación de CYRA. Crea un proyecto propio y completa auth_config.json."
        )
    return True, ""
