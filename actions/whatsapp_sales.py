# -*- coding: utf-8 -*-
"""
whatsapp_sales.py — Módulo de Integración de Ventas para WhatsApp.
Permite procesar mensajes entrantes de clientes y automatizar respuestas comerciales.
"""

from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sales_agent.sales_orchestrator import process_sales_message
from actions.whatsapp import whatsapp as whatsapp_base_tool


def process_incoming_whatsapp_message(phone_number: str, message_text: str, client_name: str = "Cliente") -> str:
    """
    Procesa un mensaje de WhatsApp a través del SalesOrchestrator y devuelve la respuesta.
    """
    response_text = process_sales_message(client_id=phone_number, message_text=message_text, client_name=client_name)
    return response_text


def send_whatsapp_sales_response(phone_number: str, message_text: str, player=None) -> str:
    """
    Envía una respuesta automática de venta a WhatsApp Web utilizando la herramienta nativa de CYRA.
    """
    params = {
        "action": "send_text",
        "receiver": phone_number,
        "message": message_text
    }
    return whatsapp_base_tool(params, player=player)


def whatsapp_sales_tool(parameters: dict, player=None) -> str:
    """
    Herramienta de CYRA para interactuar con el bot comercial de WhatsApp.
    """
    action = parameters.get("action", "process").lower()
    phone = parameters.get("phone", "")
    message = parameters.get("message", "")
    name = parameters.get("name", "Cliente")

    if not phone or not message:
        return "Error: Se requiere especificar 'phone' y 'message'."

    if action == "process":
        # Procesa el mensaje a través de los Agentes de Venta y devuelve la respuesta generada
        return process_incoming_whatsapp_message(phone, message, name)
    elif action == "send":
        # Procesa y envía directamente por WhatsApp Web
        reply = process_incoming_whatsapp_message(phone, message, name)
        return send_whatsapp_sales_response(phone, reply, player=player)
    else:
        return f"Acción '{action}' no reconocida en whatsapp_sales."
