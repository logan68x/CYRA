# -*- coding: utf-8 -*-
"""
whatsapp.py — Control de WhatsApp para CYRA 2.0.

Delegación TOTAL al servicio Node.js `whatsapp-web.js` corriendo en localhost:4000.
Esto reemplaza el antiguo esquema basado en pyautogui + webbrowser.

Endpoints usados:
  GET  /health                          -> estado del servicio
  POST /send-text                       -> enviar texto
  POST /send-image                      -> enviar imagen
  POST /send-audio                      -> enviar audio/nota de voz
  GET  /chat/<phone>/messages           -> leer mensajes de un chat
  GET  /messages/recent                 -> leer últimos mensajes de todos los chats
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

import requests
from core.whatsapp_auth import service_headers

BASE_DIR = Path(__file__).resolve().parent.parent
CONTACTS_FILE = BASE_DIR / "config" / "whatsapp_contacts.json"
SERVICE_URL = "http://localhost:4000"
TIMEOUT_SHORT = 3
TIMEOUT_LONG = 20


# ---------------------------------------------------------------------------
# Utilidades internas
# ---------------------------------------------------------------------------

def load_contacts() -> dict:
    if CONTACTS_FILE.exists():
        try:
            return json.loads(CONTACTS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_contacts(contacts: dict) -> None:
    try:
        CONTACTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        CONTACTS_FILE.write_text(
            json.dumps(contacts, indent=4, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        print(f"[WhatsApp] Error al guardar contactos: {e}")


def _service_available() -> bool:
    """Devuelve True si el servicio Node de WhatsApp responde y está autenticado."""
    try:
        r = requests.get(f"{SERVICE_URL}/health", headers=service_headers(BASE_DIR), timeout=TIMEOUT_SHORT)
        return r.status_code == 200 and bool(r.json().get("ready", False))
    except Exception:
        return False


def _resolve_phone(receiver: str, contacts: dict) -> str:
    """
    Convierte el nombre/identificador del receptor en un número de teléfono
    con prefijo internacional (lo que espera whatsapp-web.js).
    """
    import re
    receiver = str(receiver or "").strip()
    if re.fullmatch(r"[0-9]+(?:-[0-9]+)?@(?:g\.us|c\.us|lid)", receiver):
        return receiver
    if "@" in receiver:
        return ""
    digits = "".join(c for c in receiver if c.isdigit() or c == "+") if re.fullmatch(r"\+?[\d\s().-]+", receiver) else ""
    if sum(c.isdigit() for c in digits) >= 8:
        phone = digits.lstrip("+")
        if not digits.startswith("+") and not phone.startswith("54") and len(phone) < 11:
            phone = "54" + phone
        return phone

    match = contacts.get(receiver.lower())
    if match:
        return _resolve_phone(str(match["phone"]), {})

    for k, v in contacts.items():
        if receiver.lower() in k or k in receiver.lower():
            return _resolve_phone(str(v["phone"]), {})

    return ""


# ---------------------------------------------------------------------------
# Acciones expuestas al dispatcher
# ---------------------------------------------------------------------------

def whatsapp(parameters: dict, player=None) -> str:
    """
    Punto de entrada para CYRA. Acciones soportadas:
      add_contact, delete_contact, list_contacts,
      send (texto), send_image, send_audio,
      read (lee mensajes recientes del chat o del inbox).
    """
    action      = parameters.get("action", "").lower()
    receiver    = parameters.get("receiver", "")
    message     = parameters.get("message", "")
    image_path  = parameters.get("image_path", "")
    audio_path  = parameters.get("audio_path") or parameters.get("audio_file") \
                  or parameters.get("file") or parameters.get("path", "")
    caption     = parameters.get("caption", "")
    name        = parameters.get("name", "")
    phone_param = parameters.get("phone", "")
    chat_phone  = parameters.get("phone_or_name", "") or receiver
    limit       = int(parameters.get("limit", 20))

    contacts = load_contacts()

    # Normalización de alias
    if action in ("send_text", "send_msg"):
        action = "send"
    elif action in ("read_unread", "read_chat", "unread", "list_messages"):
        action = "read"

    # --------- Gestión de contactos ----------
    if action == "add_contact":
        contact_name = name or receiver
        contact_phone = phone_param
        if not contact_name or not contact_phone:
            return "Error: Para agregar un contacto se requiere 'name' y 'phone'."
        clean_phone = "".join(filter(str.isdigit, contact_phone))
        contacts[contact_name.lower()] = {"name": contact_name, "phone": clean_phone}
        save_contacts(contacts)
        return f"Contacto '{contact_name}' guardado ({clean_phone})."

    if action == "delete_contact":
        contact_name = name or receiver
        if not contact_name:
            return "Error: Falta el nombre del contacto a eliminar."
        if contacts.pop(contact_name.lower(), None):
            save_contacts(contacts)
            return f"Contacto '{contact_name}' eliminado."
        return f"No se encontró el contacto '{contact_name}'."

    if action == "list_contacts":
        if not contacts:
            return "No tenés contactos guardados."
        return "Contactos:\n" + "\n".join(
            f"• {v['name']}: {v['phone']}" for v in contacts.values()
        )

    # --------- Envío de texto o nota de voz ----------
    if action == "send":
        # Si se solicita explícitamente enviar con la voz de CYRA o como nota de voz:
        if bool(parameters.get("as_voice") or parameters.get("voice") or parameters.get("audio")):
            action = "send_audio"
        elif not receiver or not message:
            return "Error: 'receiver' y 'message' son obligatorios para enviar."
        elif not _service_available():
            return (
                "El servicio de WhatsApp (puerto 4000) no está listo. "
                "Asegurate de que esté corriendo y con el QR escaneado."
            )
        else:
            phone = _resolve_phone(receiver, contacts)
            if not phone:
                try:
                    from actions.whatsapp_secretary import _resolve_destination, load_config
                    dest, _ = _resolve_destination(receiver, load_config())
                    if dest:
                        phone = dest
                except Exception:
                    pass
            if not phone:
                return f"No pude resolver un número de teléfono o grupo para '{receiver}'. Agregalo como contacto o autorizá el grupo."
            try:
                r = requests.post(
                    f"{SERVICE_URL}/send-text", headers=service_headers(BASE_DIR),
                    json={"receiver": phone, "message": message},
                    timeout=TIMEOUT_LONG,
                )
            except Exception as e:
                return f"Error de conexión con el servicio de WhatsApp: {e}"

            if r.status_code == 200:
                if player:
                    player.write_log(f"💬 WhatsApp enviado a {receiver} ({phone})")
                return f"Mensaje enviado a '{receiver}' ({phone}) vía WhatsApp."
            return f"Error del servicio: {r.json().get('error', r.text)}"

    # --------- Envío de imagen ----------
    if action == "send_image":
        if not receiver or not image_path:
            return "Error: 'receiver' e 'image_path' son obligatorios."
        if not Path(image_path).exists():
            return f"No se encontró la imagen: {image_path}"
        if not _service_available():
            return "El servicio de WhatsApp no está listo."
        phone = _resolve_phone(receiver, contacts)
        if not phone:
            try:
                from actions.whatsapp_secretary import _resolve_destination, load_config
                dest, _ = _resolve_destination(receiver, load_config())
                if dest:
                    phone = dest
            except Exception:
                pass
        if not phone:
            return f"No pude resolver un teléfono o grupo para '{receiver}'."
        try:
            r = requests.post(
                f"{SERVICE_URL}/send-image", headers=service_headers(BASE_DIR),
                json={
                    "receiver": phone,
                    "image_url": str(Path(image_path).resolve()),
                    "caption": caption,
                },
                timeout=TIMEOUT_LONG,
            )
        except Exception as e:
            return f"Error de conexión: {e}"
        if r.status_code == 200:
            if player:
                player.write_log(f"📷 Imagen enviada a {receiver}")
            return f"Imagen enviada a '{receiver}' ({phone})."
        return f"Error del servicio: {r.json().get('error', r.text)}"

    # --------- Envío de audio ----------
    if action == "send_audio":
        if receiver and message and not audio_path:
            from actions.whatsapp_secretary import (
                _resolve_destination, load_config, send_voice_message,
            )
            cfg = load_config()
            destination, allowed = _resolve_destination(receiver, cfg)
            if destination and not allowed:
                return f"El destinatario '{receiver}' no está autorizado para envíos de voz."
            if not destination:
                destination = _resolve_phone(receiver, contacts)
            if not destination:
                return f"No se pudo resolver un destino válido para la nota de voz a '{receiver}'."
            kwargs = {}
            if "kind" in parameters:
                kwargs["kind"] = parameters["kind"]
            if "lang" in parameters:
                kwargs["lang"] = parameters["lang"]
            result = send_voice_message(destination, message, **kwargs)
            if result.get("ok"):
                if player:
                    player.write_log(f"🎙️ Nota de voz de CYRA (Kore) enviada a {receiver}")
                return f"Nota de voz con la voz de CYRA (Kore) enviada a '{receiver}'."
            return f"No se pudo enviar la nota de voz: {result.get('error', 'error desconocido')}"
        if not receiver or not audio_path:
            return "Error: 'receiver' y 'audio_path' son obligatorios."
        if not Path(audio_path).exists():
            return f"No se encontró el audio: {audio_path}"
        if not _service_available():
            return "El servicio de WhatsApp no está listo."
        phone = _resolve_phone(receiver, contacts)
        if not phone:
            try:
                from actions.whatsapp_secretary import _resolve_destination, load_config
                dest, _ = _resolve_destination(receiver, load_config())
                if dest:
                    phone = dest
            except Exception:
                pass
        if not phone:
            return f"No pude resolver un teléfono o grupo para '{receiver}'."
        try:
            r = requests.post(
                f"{SERVICE_URL}/send-audio", headers=service_headers(BASE_DIR),
                json={
                    "receiver": phone,
                    "audio_path": str(Path(audio_path).resolve()),
                    "as_voice": bool(parameters.get("as_voice", True)),
                },
                timeout=60,
            )
        except Exception as e:
            return f"Error de conexión al enviar audio: {e}"
        if r.status_code == 200:
            if player:
                player.write_log(f"🎙️ Nota de voz enviada a {receiver}")
            return f"Nota de voz enviada a '{receiver}' ({phone})."
        return f"Error del servicio: {r.json().get('error', r.text)}"

    # --------- Lectura de mensajes ----------
    if action == "read":
        if not _service_available():
            return (
                "El servicio de WhatsApp no está listo (puerto 4000). "
                "Escaneá el QR una vez y avisame para reiniciar CYRA."
            )
        return _read_messages(chat_phone or name, limit, contacts)

    # --------- Fallback ----------
    return (
        f"Acción de WhatsApp desconocida: '{action}'. "
        "Acciones válidas: add_contact, delete_contact, list_contacts, "
        "send, send_image, send_audio, read."
    )


# ---------------------------------------------------------------------------
# Lectura de mensajes
# ---------------------------------------------------------------------------

def _read_messages(target: str, limit: int, contacts: dict) -> str:
    """
    Si `target` está vacío o es 'all' / 'inbox' -> últimos mensajes de todos los chats.
    Si es un nombre o teléfono -> mensajes de ese chat.
    """
    if not target or target.lower() in ("all", "inbox", "recientes", "recent"):
        try:
            r = requests.get(f"{SERVICE_URL}/messages/recent", headers=service_headers(BASE_DIR), timeout=TIMEOUT_LONG)
        except Exception as e:
            return f"Error de conexión: {e}"
        if r.status_code != 200:
            return f"Error del servicio: {r.text}"
        data = r.json()
        msgs = data.get("messages", [])
        return _format_recent(msgs, limit)

    phone = _resolve_phone(target, contacts)
    if not phone:
        return f"No pude resolver el contacto '{target}'."

    try:
        r = requests.get(
            f"{SERVICE_URL}/chat/{phone}/messages", headers=service_headers(BASE_DIR),
            timeout=TIMEOUT_LONG,
        )
    except Exception as e:
        return f"Error de conexión: {e}"

    if r.status_code == 200:
        data = r.json()
        msgs = data.get("messages", [])
        return _format_chat(phone, msgs, limit)
    if r.status_code == 404:
        return f"No hay chat con el número {phone}. ¿Existe esa conversación?"
    return f"Error del servicio: {r.text}"


def _format_chat(phone: str, messages: List[dict], limit: int) -> str:
    if not messages:
        return f"No hay mensajes recientes en el chat {phone}."
    lines = [f"Últimos {min(limit, len(messages))} mensajes de {phone}:"]
    for m in messages[-limit:]:
        ts = m.get("timestamp") or m.get("_data", {}).get("messageTimestamp") or ""
        sender = m.get("from") or m.get("sender", "?")
        body = (m.get("body") or m.get("content") or "").strip()
        prefix = "Vos" if m.get("fromMe") else str(sender)
        lines.append(f"[{ts}] {prefix}: {body or '[archivo]'}")
    return "\n".join(lines)


def _format_recent(messages: List[dict], limit: int) -> str:
    if not messages:
        return "No hay mensajes recientes en el historial."
    lines = [f"Últimos {min(limit, len(messages))} mensajes:"]
    for m in messages[-limit:]:
        ts = m.get("sendTime") or m.get("timestamp") or ""
        sender = m.get("sender", "?")
        body = (m.get("content") or m.get("body") or "").strip()
        prefix = "Vos" if m.get("fromMe") else str(sender)
        lines.append(f"[{ts}] {prefix}: {body or '[archivo]'}")
    return "\n".join(lines)
