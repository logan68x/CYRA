"""
digital_employee.py — CYRA como Empleado Digital empresarial.

Un Empleado Digital es una instancia de CYRA configurada para operar
de forma autónoma en nombre de una empresa, atendiendo:
  - Correos entrantes (Gmail, Outlook via IMAP)
  - Mensajes de WhatsApp y Telegram
  - Generación de reportes programados
  - Consultas a base de datos de la empresa
  - Comunicación con Hermes Agent para procesamiento complejo
"""

import json
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config" / "cyra_config.json"


DEFAULT_EMPLOYEE_CONFIG = {
    "enabled": False,
    "employee_name": "CYRA",
    "company_name": "",
    "company_cuit": "",
    "company_description": "",
    "operation_mode": "desktop",    # "desktop" | "server" | "hybrid"
    
    "channels": {
        "email": {"enabled": False, "account": ""},
        "telegram": {"enabled": False, "bot_token": ""},
        "whatsapp": {"enabled": False}
    },
    
    "knowledge_base": {
        "paths": [],                 # Rutas a documentos/PDFs/CSV
        "database_connections": [],  # Conexiones a bases de datos
        "product_catalog": "",       # Ruta al catálogo de productos
        "price_list": "",            # Ruta a lista de precios
        "faqs": ""                   # Ruta al archivo de FAQs
    },
    
    "autonomy": {
        "reply_emails": True,
        "reply_messages": True,
        "create_quotes": True,       # Crear presupuestos
        "process_orders": False,     # Procesar pedidos
        "generate_reports": True,
        "require_confirmation_for": ["process_orders", "send_invoice"]
    },
    
    "schedule": {
        "always_on": True,
        "business_hours": {"start": "08:00", "end": "20:00"},
        "timezone": "America/Argentina/Buenos_Aires",
        "daily_report_time": "18:00"
    }
}


def digital_employee(action: str, **kwargs) -> str:
    """
    Control de CYRA como Empleado Digital.
    """
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        emp_cfg = cfg.get("digital_employee", DEFAULT_EMPLOYEE_CONFIG)
    except Exception:
        emp_cfg = DEFAULT_EMPLOYEE_CONFIG
    
    if action == "status":
        enabled = emp_cfg.get("enabled", False)
        name = emp_cfg.get("employee_name", "CYRA")
        company = emp_cfg.get("company_name", "Sin configurar")
        mode = emp_cfg.get("operation_mode", "desktop")
        channels = emp_cfg.get("channels", {})
        active_channels = [ch for ch, conf in channels.items() if conf.get("enabled")]
        
        status = "activo" if enabled else "inactivo"
        channels_str = ", ".join(active_channels) if active_channels else "ninguno"
        
        return (
            f"Empleado Digital '{name}' — {status.upper()}\n"
            f"Empresa: {company}\n"
            f"Modo: {mode}\n"
            f"Canales activos: {channels_str}"
        )
    
    if action == "handle_inquiry":
        message = kwargs.get("message", "")
        channel = kwargs.get("channel", "unknown")
        client_name = kwargs.get("client_name", "Cliente")
        
        if not message:
            return "Mensaje vacío"
        
        try:
            from actions.hermes_connector import hermes_query, hermes_status
            if hermes_status().get("status") == "online":
                return hermes_query(
                    question=message,
                    context={"client": client_name, "channel": channel},
                    knowledge_scope="all"
                )
        except ImportError:
            pass
        
        return f"Hola {client_name}, CYRA procesó tu solicitud en el canal {channel}."
    
    if action == "add_knowledge":
        path = kwargs.get("path", "")
        if not path or not Path(path).exists():
            return f"Ruta no válida o inaccesible: {path}"
        
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            paths = cfg.setdefault("digital_employee", {}).setdefault(
                "knowledge_base", {}
            ).setdefault("paths", [])
            
            if path not in paths:
                paths.append(path)
                CONFIG_FILE.write_text(
                    json.dumps(cfg, indent=2, ensure_ascii=False),
                    encoding="utf-8"
                )
                return f"Documento de empresa añadido a la base de conocimiento: {path}"
            return f"El documento ya existía en la base de conocimiento."
        except Exception as e:
            return f"Error al añadir conocimiento: {e}"
    
    return f"Acción '{action}' no reconocida."
