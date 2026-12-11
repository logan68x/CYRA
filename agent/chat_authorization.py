"""Autorización de Chat CYRA - Control de Destinatarios.

Responsabilidades:
- Mantener lista de chats/usuarios/grupos autorizados
- Verificar si un destinatario está autorizado para recibir respuestas de CYRA
- Gestionar permisos por conversación y por destinatario
- Registrar autorizaciones y revocaciones

Almacena configuración en: <Vault>/CYRA_Agents/Authorization/
Estado en config/agent_activity.json
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from agent.company_orchestrator import AGENTS

_AGENTS_BY_ID = {agent.agent_id: agent for agent in AGENTS}


def _get_vault_dir() -> Path:
    """Obtener directorio del Vault de Obsidian."""
    try:
        from actions.obsidian_brain import get_vault_dir
        return Path(str(get_vault_dir()))
    except Exception:
        return Path.home() / "ObsidianVault"


def _auth_dir() -> Path:
    """Directorio para configuración de autorización."""
    path = _get_vault_dir() / "CYRA_Agents" / "Authorization"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


_NOW = lambda: datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


# Estado por defecto: autorización global habilitada
DEFAULT_AUTHORIZATION: Dict[str, Any] = {
    "global_enabled": True,
    "allowed_chats": [],  # Lista vacía = todos los chats permitidos
    "allowed_users": [],  # Lista vacía = todos los usuarios permitidos
    "allowed_groups": [],  # Lista vacía = todos los grupos permitidos
    "blocked_chats": [],
    "blocked_users": [],
    "blocked_groups": [],
    "last_updated": _NOW(),
}


_authorization_config: Optional[Dict[str, Any]] = None


def load_config() -> Dict[str, Any]:
    """Cargar o crear la configuración de autorización."""
    global _authorization_config
    if _authorization_config is not None:
        return _authorization_config
    
    auth_path = _auth_dir() / "chat_authorization.json"
    if auth_path.exists():
        try:
            with open(auth_path, "r", encoding="utf-8") as f:
                _authorization_config = json.load(f)
            return _authorization_config
        except Exception:
            pass
    
    # Usar configuración por defecto y guardarla
    _authorization_config = DEFAULT_AUTHORIZATION.copy()
    auth_path.write_text(
        json.dumps(_authorization_config, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    return _authorization_config


def save_config() -> None:
    """Guardar la configuración actual."""
    global _authorization_config
    if _authorization_config is None:
        return
    
    auth_path = _auth_dir() / "chat_authorization.json"
    try:
        auth_path.write_text(
            json.dumps(_authorization_config, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
    except Exception:
        pass


def is_chat_explicitly_blocked(chat_id: str, user_id: str = "", group_id: str = "") -> bool:
    """Devuelve True si el chat está bloqueado explícitamente o la autorización global está apagada."""
    config = load_config()
    if not config.get("global_enabled", True):
        return True
    if chat_id in config.get("blocked_chats", []):
        return True
    if user_id and user_id in config.get("blocked_users", []):
        return True
    if group_id and group_id in config.get("blocked_groups", []):
        return True
    return False


def is_chat_allowed(chat_id: str, user_id: str = "", group_id: str = "", enforce_whitelist: bool = True) -> bool:
    """Verificar si un chat está autorizado para recibir respuestas de CYRA."""
    config = load_config()
    
    # Si la autorización global está deshabilitada, bloquear todo
    if not config.get("global_enabled", True):
        return False
    
    allowed_chats = config.get("allowed_chats", [])
    blocked_chats = config.get("blocked_chats", [])
    allowed_users = config.get("allowed_users", [])
    allowed_groups = config.get("allowed_groups", [])

    # Lista negra explícita siempre bloquea primero
    if chat_id in blocked_chats:
        return False
    if user_id and user_id in config.get("blocked_users", []):
        return False
    if group_id and group_id in config.get("blocked_groups", []):
        return False

    # Si hay whitelists definidas y aplica enforce_whitelist, validar membresía
    if enforce_whitelist:
        if allowed_chats and chat_id not in allowed_chats:
            return False
        if allowed_users and user_id and user_id not in allowed_users:
            return False
        if allowed_groups and group_id and group_id not in allowed_groups:
            return False

    return True


def add_allowed_chat(chat_id: str) -> bool:
    """Añadir un chat a la lista permitida."""
    config = load_config()
    allowed = config.setdefault("allowed_chats", [])
    if chat_id not in allowed:
        allowed.append(chat_id)
        config["last_updated"] = _NOW()
        save_config()
        return True
    return False


def remove_allowed_chat(chat_id: str) -> bool:
    """Quitar un chat de la lista permitida."""
    config = load_config()
    allowed = config.get("allowed_chats", [])
    if chat_id in allowed:
        allowed.remove(chat_id)
        config["last_updated"] = _NOW()
        save_config()
        return True
    return False


def block_chat(chat_id: str) -> bool:
    """Bloquear un chat específico."""
    config = load_config()
    blocked = config.setdefault("blocked_chats", [])
    if chat_id not in blocked:
        blocked.append(chat_id)
        # Remover deallowed si estaba ahí
        if chat_id in config.get("allowed_chats", []):
            config["allowed_chats"].remove(chat_id)
        config["last_updated"] = _NOW()
        save_config()
        return True
    return False


def unblock_chat(chat_id: str) -> bool:
    """Desbloquear un chat."""
    config = load_config()
    blocked = config.get("blocked_chats", [])
    if chat_id in blocked:
        blocked.remove(chat_id)
        config["last_updated"] = _NOW()
        save_config()
        return True
    return False


def set_global_enabled(enabled: bool) -> bool:
    """Habilitar/deshabilitar autorización global."""
    config = load_config()
    config["global_enabled"] = enabled
    config["last_updated"] = _NOW()
    save_config()
    return True


def get_authorization_status() -> Dict[str, Any]:
    """Obtener estado actual de autorización."""
    return load_config()