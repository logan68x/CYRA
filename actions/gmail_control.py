"""gmail_control.py — Control completo de Gmail via Google API.

Requiere:
    1. Crear proyecto en Google Cloud Console (console.cloud.google.com)
    2. Habilitar Gmail API
    3. Crear credenciales OAuth 2.0 (tipo Desktop App)
    4. Descargar credentials.json y ponerlo en config/google_credentials.json
    5. La primera vez que se use, abre el navegador para autorizar.
       El token se guarda en config/google_token.json para reutilizar.

Scopes: gmail.modify (leer, enviar, archivar, eliminar)
"""

import json
import base64
import threading
from pathlib import Path
from email.mime.text import MIMEText
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent
CREDENTIALS_FILE = BASE_DIR / "config" / "google_credentials.json"
TOKEN_FILE = BASE_DIR / "config" / "google_token.json"

def _format_date(date_str):
    if not date_str:
        return "?"
    try:
        from email.utils import parsedate_to_datetime
        from zoneinfo import ZoneInfo
        tz_name = "America/Argentina/Buenos_Aires"
        try:
            cfg_path = BASE_DIR / "config" / "api_keys.json"
            if not cfg_path.exists():
                cfg_path = BASE_DIR / "config" / "cyra_config.json"
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                tz_name = cfg.get("timezone") or "America/Argentina/Buenos_Aires"
        except Exception:
            pass
        
        dt = parsedate_to_datetime(date_str)
        dt_local = dt.astimezone(ZoneInfo(tz_name))
        return dt_local.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return date_str[:22]

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar.events",
]

_lock = threading.Lock()


def _get_service():
    """Obtiene el servicio autenticado de Gmail."""
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    if not CREDENTIALS_FILE.exists():
        return None, ("No se encontro google_credentials.json en config/. "
                      "Descargalo de Google Cloud Console (OAuth 2.0 Desktop).")

    creds = None
    if TOKEN_FILE.exists():
        try:
            import json as _json
            token_data = _json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
            if token_data.get("refresh_token"):
                creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
        except Exception:
            creds = None

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
            except Exception:
                creds = None
        if not creds:
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=8090, open_browser=True, prompt="consent")
            TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    service = build("gmail", "v1", credentials=creds)
    return service, None


def _decode_body(payload):
    """Extrae el texto del cuerpo de un mensaje."""
    if payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", errors="replace")
    parts = payload.get("parts", [])
    for part in parts:
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            return base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", errors="replace")
    for part in parts:
        if part.get("mimeType") == "text/html" and part.get("body", {}).get("data"):
            raw = base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", errors="replace")
            import re
            return re.sub(r"<[^>]+>", "", raw)[:2000]
    return "(sin contenido de texto)"


def gmail_control(parameters: dict, player=None) -> str:
    """Punto de entrada principal para la herramienta de Gmail."""
    action = str(parameters.get("action", "inbox")).lower().strip()

    # Abrir Gmail en el navegador (no necesita la API de Gmail).
    if action in ("open", "abrir", "open_web"):
        import webbrowser
        try:
            webbrowser.open("https://mail.google.com/mail/u/0/#inbox")
        except Exception as e:
            return f"No pude abrir Gmail: {e}"
        if player:
            try:
                player.write_log("Gmail: abriendo en el navegador.")
            except Exception:
                pass
        return "Abriendo tu correo de Gmail en el navegador, señor."

    with _lock:
        service, err = _get_service()
    if err:
        return err

    try:
        if action == "inbox":
            return _inbox(service, parameters)
        elif action == "read":
            return _read(service, parameters)
        elif action == "send":
            return _send(service, parameters)
        elif action == "reply":
            return _reply(service, parameters)
        elif action == "search":
            return _search(service, parameters)
        elif action == "archive":
            return _archive(service, parameters)
        elif action == "delete":
            return _delete(service, parameters)
        elif action == "mark_read":
            return _mark_read(service, parameters)
        elif action == "bulk_clear_notifications":
            return _bulk_clear_notifications(service, parameters)
        elif action == "labels":
            return _labels(service)
        else:
            return f"Accion '{action}' no reconocida. Usa: inbox, read, send, reply, search, archive, delete, mark_read, labels."
    except Exception as e:
        return f"Error en Gmail: {e}"


def _inbox(service, params):
    count = int(params.get("count", 5))
    results = service.users().messages().list(
        userId="me", maxResults=count, labelIds=["INBOX"]
    ).execute()
    messages = results.get("messages", [])
    if not messages:
        return "Bandeja vacia. No hay correos nuevos."
    lines = [f"Bandeja de entrada ({len(messages)} correos):"]
    for m in messages:
        msg = service.users().messages().get(userId="me", id=m["id"], format="metadata",
              metadataHeaders=["From", "Subject", "Date"]).execute()
        headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
        from_str = headers.get("From", "?")
        subject = headers.get("Subject", "(sin asunto)")
        date = _format_date(headers.get("Date", ""))
        unread = "UNREAD" in msg.get("labelIds", [])
        marker = "●" if unread else "○"
        lines.append(f"  {marker} [{m['id'][:8]}] {from_str[:30]} — {subject[:50]}  ({date})")
    return "\n".join(lines)


def get_startup_mail_summary(limit: int = 5) -> dict:
    """Consulta Gmail al iniciar sin abrir OAuth ni modificar el estado de los mensajes.

    Devuelve la cantidad de no leídos en la bandeja principal y una vista breve de
    los cinco más recientes. Si Gmail aún no fue vinculado, informa el estado sin
    abrir el navegador durante el arranque.
    """
    limit = max(1, min(int(limit or 5), 5))
    if not TOKEN_FILE.exists():
        return {"ok": True, "connected": False, "unread_count": 0, "messages": []}

    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build

        with _lock:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
            if not creds.valid:
                if creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
                else:
                    return {
                        "ok": False,
                        "connected": False,
                        "unread_count": 0,
                        "messages": [],
                        "error": "La autorización de Gmail necesita renovarse.",
                    }
            service = build("gmail", "v1", credentials=creds, cache_discovery=False)

        listing = service.users().messages().list(
            userId="me",
            q="in:inbox is:unread category:primary",
            maxResults=limit,
        ).execute()
        refs = listing.get("messages", [])
        unread_count = int(listing.get("resultSizeEstimate", len(refs)) or len(refs))

        from email.header import decode_header, make_header
        from email.utils import parseaddr
        from html import unescape
        import re

        def decode_value(value: str) -> str:
            try:
                return str(make_header(decode_header(value or ""))).strip()
            except Exception:
                return str(value or "").strip()

        messages = []
        for ref in refs[:limit]:
            msg = service.users().messages().get(
                userId="me",
                id=ref["id"],
                format="metadata",
                metadataHeaders=["From", "Subject", "Date"],
            ).execute()
            headers = {
                h.get("name", "").lower(): decode_value(h.get("value", ""))
                for h in msg.get("payload", {}).get("headers", [])
            }
            sender_raw = headers.get("from", "Remitente desconocido")
            sender_name, sender_email = parseaddr(sender_raw)
            sender = decode_value(sender_name) or sender_email or sender_raw
            snippet = unescape(str(msg.get("snippet", "") or ""))
            snippet = re.sub(r"\s+", " ", snippet).strip()
            messages.append({
                "sender": sender[:80],
                "subject": (headers.get("subject") or "Sin asunto")[:140],
                "snippet": snippet[:240],
                "date": _format_date(headers.get("date", "")),
            })

        return {
            "ok": True,
            "connected": True,
            "unread_count": unread_count,
            "messages": messages,
        }
    except Exception as exc:
        return {
            "ok": False,
            "connected": True,
            "unread_count": 0,
            "messages": [],
            "error": str(exc),
        }


def _read(service, params):
    msg_id = params.get("message_id", "")
    if not msg_id:
        return "Necesito el message_id del correo a leer. Usa action=inbox primero."
    # Buscar el mensaje completo (message_id puede ser parcial)
    full_id = _resolve_id(service, msg_id)
    if not full_id:
        return f"No encontre un correo con id '{msg_id}'."
    msg = service.users().messages().get(userId="me", id=full_id, format="full").execute()
    headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
    body = _decode_body(msg.get("payload", {}))
    return (
        f"De: {headers.get('From', '?')}\n"
        f"Para: {headers.get('To', '?')}\n"
        f"Asunto: {headers.get('Subject', '(sin asunto)')}\n"
        f"Fecha: {_format_date(headers.get('Date', ''))}\n"
        f"---\n{body[:3000]}"
    )


def _send(service, params):
    to = params.get("to", "")
    subject = params.get("subject", "")
    body = params.get("body", "")
    if not to:
        return "Necesito el destinatario (to) para enviar el correo."
    if not body:
        return "Necesito el cuerpo (body) del correo."
    msg = MIMEText(body)
    msg["to"] = to
    msg["subject"] = subject or "(sin asunto)"
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    return f"Correo enviado a {to}."


def _reply(service, params):
    msg_id = params.get("message_id", "")
    body = params.get("body", "")
    if not msg_id or not body:
        return "Necesito message_id y body para responder."
    full_id = _resolve_id(service, msg_id)
    if not full_id:
        return f"No encontre correo con id '{msg_id}'."
    orig = service.users().messages().get(userId="me", id=full_id, format="metadata",
           metadataHeaders=["From", "Subject", "Message-ID"]).execute()
    headers = {h["name"]: h["value"] for h in orig.get("payload", {}).get("headers", [])}
    to = headers.get("From", "")
    subject = "Re: " + headers.get("Subject", "")
    msg = MIMEText(body)
    msg["to"] = to
    msg["subject"] = subject
    msg["In-Reply-To"] = headers.get("Message-ID", "")
    msg["References"] = headers.get("Message-ID", "")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw, "threadId": orig.get("threadId")}).execute()
    return f"Respuesta enviada a {to}."


def _search(service, params):
    query = params.get("query", "")
    count = int(params.get("count", 5))
    if not query:
        return "Necesito un query de busqueda (ej: 'from:juan', 'subject:factura')."
    results = service.users().messages().list(userId="me", maxResults=count, q=query).execute()
    messages = results.get("messages", [])
    if not messages:
        return f"No encontre correos con: {query}"
    lines = [f"Resultados para '{query}' ({len(messages)}):"]
    for m in messages:
        msg = service.users().messages().get(userId="me", id=m["id"], format="metadata",
              metadataHeaders=["From", "Subject"]).execute()
        headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
        lines.append(f"  [{m['id'][:8]}] {headers.get('From', '?')[:30]} — {headers.get('Subject', '')[:50]}")
    return "\n".join(lines)


def _archive(service, params):
    msg_id = params.get("message_id", "")
    if not msg_id:
        return "Necesito message_id para archivar."
    full_id = _resolve_id(service, msg_id)
    if not full_id:
        return f"No encontre correo con id '{msg_id}'."
    service.users().messages().modify(userId="me", id=full_id, body={"removeLabelIds": ["INBOX"]}).execute()
    return "Correo archivado."


def _delete(service, params):
    msg_id = params.get("message_id", "")
    if not msg_id:
        return "Necesito message_id para eliminar."
    full_id = _resolve_id(service, msg_id)
    if not full_id:
        return f"No encontre correo con id '{msg_id}'."
    service.users().messages().trash(userId="me", id=full_id).execute()
    return "Correo movido a la papelera."


def _mark_read(service, params):
    msg_id = params.get("message_id", "")
    if not msg_id:
        return "Necesito message_id para marcar como leido."
    full_id = _resolve_id(service, msg_id)
    if not full_id:
        return f"No encontre correo con id '{msg_id}'."
    service.users().messages().modify(userId="me", id=full_id, body={"removeLabelIds": ["UNREAD"]}).execute()
    return "Correo marcado como leido."


def _labels(service):
    results = service.users().labels().list(userId="me").execute()
    labels = results.get("labels", [])
    return "Etiquetas: " + ", ".join(l["name"] for l in labels)


def _resolve_id(service, partial_id):
    """Resuelve un ID parcial (8 chars) al ID completo del mensaje."""
    if len(partial_id) > 10:
        return partial_id
    # Buscar en los ultimos mensajes
    results = service.users().messages().list(userId="me", maxResults=20).execute()
    for m in results.get("messages", []):
        if m["id"].startswith(partial_id):
            return m["id"]
    return None


def send_alert_email_with_attachment(to_email: str, subject: str, body_text: str, attachment_bytes: bytes, filename: str = "rostro.jpg") -> dict:
    """Envía un correo con archivo de imagen adjunto a través de Gmail API."""
    try:
        from email.mime.multipart import MIMEMultipart
        from email.mime.text import MIMEText
        from email.mime.image import MIMEImage

        with _lock:
            service, err = _get_service()
        if err or not service:
            print(f"[GMAIL ALERT] No se pudo enviar correo (sin credenciales Gmail): {err}")
            return {"ok": False, "error": str(err)}

        msg = MIMEMultipart()
        msg["to"] = to_email
        msg["subject"] = subject
        msg.attach(MIMEText(body_text, "plain", "utf-8"))

        if attachment_bytes:
            img = MIMEImage(attachment_bytes, name=filename)
            img.add_header("Content-Disposition", f"attachment; filename=\"{filename}\"")
            msg.attach(img)

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
        print(f"[GMAIL ALERT] Correo de alerta enviado exitosamente a {to_email}")
        return {"ok": True}
    except Exception as e:
        print(f"[GMAIL ALERT] Error enviando correo con adjunto: {e}")
        return {"ok": False, "error": str(e)}


def _bulk_clear_notifications(service, params):
    """Elimina de forma masiva todos los correos de la categoría 'Notificaciones'."""
    try:
        # Buscar mensajes en la categoría Notificaciones
        results = service.users().messages().list(
            userId="me", q="category:notifications"
        ).execute()
        messages = results.get("messages", [])
        
        if not messages:
            return "No se encontraron correos en la categoría 'Notificaciones'."

        # Eliminar mensajes uno por uno (la API de Gmail no tiene bulk delete por query)
        count = 0
        for m in messages:
            service.users().messages().delete(userId="me", id=m["id"]).execute()
            count += 1
        
        return f"Listo, señor. Se eliminaron {count} correos de la categoría 'Notificaciones'."
    except Exception as e:
        return f"Error al eliminar notificaciones: {e}"

# Modificar gmail_control para incluir _bulk_clear_notifications
# (Esta parte se haría manualmente en un editor, pero como estoy en self_edit, asumo que el append_file lo agrega al final y debo invocarlo desde gmail_control)
# Nota: No puedo modificar la función principal gmail_control con append_file, usaré edit_file para inyectar la llamada.
