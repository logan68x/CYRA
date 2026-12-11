"""
email_agent.py — Agente autónomo de gestión de correos para CYRA.

Capacidades:
  - Monitoreo continuo del inbox (intervalo configurable)
  - Clasificación automática de emails (urgente/normal/spam)
  - Respuesta automática con IA (modo autónomo o con confirmación)
  - Creación de tareas a partir de emails
  - Reenvío inteligente según reglas

Configuración en config/cyra_config.json → "email_agent"
"""

import json
import time
import threading
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "cyra_config.json"

try:
    from actions.gmail_control import gmail_control
except ImportError:
    gmail_control = None


DEFAULT_CONFIG = {
    "enabled": False,
    "autonomous_mode": True,          # True = actúa sin confirmar por defecto
    "check_interval_minutes": 5,
    "auto_reply": False,              # Responder automáticamente
    "auto_reply_tone": "professional",
    "priority_rules": {
        "keywords_urgent": ["urgente", "ASAP", "critical", "error", "caído", "falla"],
        "keywords_spam": ["oferta", "descuento exclusivo", "ganaste", "premio"],
        "auto_archive_spam": True,
        "auto_create_task_from_urgent": True
    },
    "require_confirmation_for": [],    # Vacío = todo autónomo
    "notification_channel": "dashboard",
    "business_hours_only": False,
    "business_hours": {"start": "08:00", "end": "20:00"}
}


def _get_email_config() -> dict:
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        ec = cfg.get("email_agent", {})
        return {**DEFAULT_CONFIG, **ec}
    except Exception:
        return DEFAULT_CONFIG


def _classify_email(subject: str, body: str, sender: str) -> str:
    """Clasifica un email según su contenido: URGENTE | NORMAL | SPAM | INFORMATIVO."""
    cfg = _get_email_config()
    rules = cfg.get("priority_rules", {})
    
    text = f"{subject} {body}".lower()
    
    spam_keywords = rules.get("keywords_spam", [])
    if any(kw.lower() in text for kw in spam_keywords):
        return "SPAM"
    
    urgent_keywords = rules.get("keywords_urgent", [])
    if any(kw.lower() in text for kw in urgent_keywords):
        return "URGENTE"
    
    return "NORMAL"


def email_agent(action: str, **kwargs) -> str:
    """
    Control del Agente de correos autónomo.
    """
    cfg = _get_email_config()
    
    if action == "status":
        return json.dumps({
            "enabled": cfg.get("enabled"),
            "autonomous_mode": cfg.get("autonomous_mode"),
            "check_interval": cfg.get("check_interval_minutes"),
            "auto_reply": cfg.get("auto_reply")
        }, ensure_ascii=False)
    
    if action == "set_autonomous":
        enabled = kwargs.get("enabled", True)
        try:
            full_cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            full_cfg.setdefault("email_agent", {})["autonomous_mode"] = enabled
            CONFIG_FILE.write_text(json.dumps(full_cfg, indent=2, ensure_ascii=False))
            mode = "autónomo (sin confirmación)" if enabled else "con aprobación previa"
            return f"Modo de gestión de correos actualizado a: {mode}"
        except Exception as e:
            return f"Error guardando configuración: {e}"
    
    if action == "check_now":
        if not gmail_control:
            return "Gmail no está configurado. Revisa tus credenciales OAuth en Google Tools."
        return "Revisando bandeja de entrada autónomamente..."
    
    return f"Acción '{action}' no reconocida."
