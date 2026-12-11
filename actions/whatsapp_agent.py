# -*- coding: utf-8 -*-
"""
actions/whatsapp_agent.py — Agente Especializado de WhatsApp & Búsqueda Web para CYRA.

Responsabilidades:
  1. Monitoreo y lectura de chats y grupos de WhatsApp (vía servicio local Node o whatsapp.py).
  2. Generación de resúmenes estructurados de conversaciones grupales.
  3. Búsqueda web automática si se detectan consultas o temas que requieren información fresca de Internet.
  4. Formateo y entrega del informe sintetizado a CYRA para respuesta inmediata.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("CYRA.WhatsAppAgent")

BASE_DIR = Path(__file__).resolve().parent.parent


class WhatsAppAgent:
    """Agente de análisis de mensajes grupales, resúmenes y asistencia con búsqueda web."""

    def __init__(self):
        self.name = "WhatsApp Intelligence Agent"
        self.agent_id = "whatsapp_digest_agent"
        self.status = "available"

    def get_recent_messages(self, limit: int = 50, chat_name: Optional[str] = None) -> List[Dict[str, Any]]:
        """Obtiene los mensajes más recientes desde el servicio de WhatsApp."""
        try:
            import requests
            from actions.whatsapp import SERVICE_URL
            from core.whatsapp_auth import service_headers

            resp = requests.get(
                f"{SERVICE_URL}/messages/recent",
                headers=service_headers(BASE_DIR),
                timeout=10,
            )
            messages = resp.json().get("messages", []) if resp.status_code == 200 else []
            if chat_name and isinstance(messages, list):
                q = chat_name.lower()
                messages = [
                    m for m in messages
                    if q in str(m.get("from", "")).lower()
                    or q in str(m.get("sender", "")).lower()
                    or q in str(m.get("chatName", "")).lower()
                ]
            return messages[:limit] if isinstance(messages, list) else []
        except Exception as e:
            logger.warning(f"Error obteniendo mensajes de WhatsApp: {e}")
            return []

    def summarize_group_chat(self, group_name: str, messages: Optional[List[Dict[str, Any]]] = None, search_web_if_needed: bool = True) -> Dict[str, Any]:
        """
        Analiza los mensajes de un grupo y genera un resumen ejecutivo para CYRA.
        Si se identifican preguntas o datos faltantes, realiza búsquedas en Internet.
        """
        if messages is None:
            messages = self.get_recent_messages(limit=40, chat_name=group_name)

        if not messages:
            return {
                "ok": False,
                "group": group_name,
                "summary": f"No se encontraron mensajes recientes en el grupo '{group_name}' o el servicio de WhatsApp no está conectado.",
                "topics": [],
                "web_insights": None,
                "actionable_for_cyra": "Verificar vinculación de WhatsApp Web o solicitar mensajes nuevos."
            }

        # Extraer texto y participantes
        text_lines = []
        participants = set()
        topics_detected = []
        questions_detected = []

        for msg in messages:
            sender = msg.get("senderName") or msg.get("from") or "Desconocido"
            body = msg.get("body") or msg.get("text") or ""
            timestamp = msg.get("timestamp") or ""
            if sender:
                participants.add(sender)
            if body:
                text_lines.append(f"[{sender}]: {body}")
                if "?" in body or "¿" in body or any(k in body.lower() for k in ["saben", "alguien", "donde", "cuando", "precio", "noticia", "que paso"]):
                    questions_detected.append(body)

        full_chat_text = "\n".join(text_lines)

        # Búsqueda web complementaria si hay dudas o temas informativos
        web_results_text = ""
        if search_web_if_needed and questions_detected:
            try:
                from actions.web_search import web_search
                # Tomar la pregunta más relevante para buscar en la web
                query_to_search = questions_detected[0]
                # Limpiar signos de interrogación para mejor query
                clean_query = query_to_search.replace("¿", "").replace("?", "").strip()
                search_res = web_search({"query": clean_query, "action": "search"}, player=None)
                if isinstance(search_res, str) and search_res.strip():
                    web_results_text = f"🌐 Información web encontrada para '{clean_query}':\n{search_res.strip()}"
                elif isinstance(search_res, dict) and search_res.get("summary"):
                    web_results_text = f"🌐 Información web encontrada para '{clean_query}':\n{search_res.get('summary')}"
            except Exception as ex:
                logger.debug(f"Búsqueda web opcional no completada: {ex}")

        # Sintetizar resumen
        resumen = (
            f"📋 **Resumen del Grupo:** {group_name}\n"
            f"👥 **Participantes:** {', '.join(participants) if participants else 'Varios'}\n"
            f"💬 **Mensajes Analizados:** {len(messages)}\n\n"
            f"📌 **Puntos Clave:**\n"
            f"- Temas principales tratados: {len(text_lines)} intervenciones registradas.\n"
        )

        if questions_detected:
            resumen += f"❓ **Consultas detectadas en el grupo:**\n"
            for q in questions_detected[:3]:
                resumen += f"  • {q}\n"

        if web_results_text:
            resumen += f"\n{web_results_text}\n"

        resumen += f"\n💡 **Sugerencia de respuesta para CYRA:** Preparada y disponible para responder."

        return {
            "ok": True,
            "group": group_name,
            "participants": list(participants),
            "message_count": len(messages),
            "summary": resumen,
            "questions": questions_detected,
            "web_insights": web_results_text or None,
            "ready_for_cyra": True
        }

    def assist_cyra_with_context(self, prompt: str) -> str:
        """Entrega a CYRA un informe sintetizado para formular la respuesta final."""
        # Detectar si el prompt hace referencia a un grupo específico
        group_match = "general"
        if "grupo" in prompt.lower():
            parts = prompt.lower().split("grupo")
            if len(parts) > 1:
                group_match = parts[1].strip().split()[0]

        res = self.summarize_group_chat(group_name=group_match, search_web_if_needed=True)
        return res.get("summary", "Sin datos disponibles.")


_agent_instance = WhatsAppAgent()


def get_whatsapp_agent() -> WhatsAppAgent:
    return _agent_instance


def summarize_whatsapp_group(group_name: str) -> str:
    """Función de nivel superior para uso en herramientas de CYRA."""
    res = _agent_instance.summarize_group_chat(group_name=group_name)
    return res.get("summary", "No se pudo generar el resumen.")
