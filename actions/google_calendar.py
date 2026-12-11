"""google_calendar.py — Control de Google Calendar via Google API.

Requiere:
    1. Crear proyecto en Google Cloud Console (console.cloud.google.com)
    2. Habilitar Google Calendar API
    3. Crear credenciales OAuth 2.0 (tipo Desktop App)
    4. Descargar credentials.json y ponerlo en config/google_credentials.json
    5. La primera vez que se use, abre el navegador para autorizar.
       El token se guarda en config/google_token_calendar.json para reutilizar.

Scopes: calendar.events (leer y escribir eventos)
"""

import json
import threading
from pathlib import Path
from datetime import datetime, timedelta

BASE_DIR = Path(__file__).resolve().parent.parent
CREDENTIALS_FILE = BASE_DIR / "config" / "google_credentials.json"
TOKEN_FILE = BASE_DIR / "config" / "google_token.json"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar.events",
]

_lock = threading.Lock()


def _get_timezone():
    """Obtiene la zona horaria IANA configurada o del sistema operativo (para Google Calendar API)."""
    # 1) Leer de la configuración
    try:
        cfg_path = BASE_DIR / "config" / "api_keys.json"
        if not cfg_path.exists():
            cfg_path = BASE_DIR / "config" / "cyra_config.json"
        if cfg_path.exists():
            import json as _json
            cfg = _json.loads(cfg_path.read_text(encoding="utf-8"))
            tz_name = cfg.get("timezone", "").strip()
            if tz_name:
                return tz_name
    except Exception:
        pass
    # 2) Python 3.9+: nombre IANA directo si está disponible
    try:
        local_tz = datetime.now().astimezone().tzinfo
        tz_key = getattr(local_tz, "key", None)
        if tz_key:
            return tz_key
    except Exception:
        pass
    # 2) tzlocal si está instalado
    try:
        import tzlocal
        return str(tzlocal.get_localzone())
    except Exception:
        pass
    # 3) Windows: mapear el nombre de zona de Windows a IANA
    try:
        import subprocess
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-TimeZone).Id"],
            capture_output=True, text=True, timeout=5,
            creationflags=0x08000000,
        )
        win_tz = (out.stdout or "").strip()
        win_to_iana = {
            "SA Pacific Standard Time": "America/Bogota",
            "Pacific SA Standard Time": "America/Santiago",
            "SA Eastern Standard Time": "America/Cayenne",
            "Argentina Standard Time": "America/Argentina/Buenos_Aires",
            "E. South America Standard Time": "America/Sao_Paulo",
            "Central Standard Time (Mexico)": "America/Mexico_City",
            "Eastern Standard Time": "America/New_York",
            "Central Standard Time": "America/Chicago",
            "Mountain Standard Time": "America/Denver",
            "Pacific Standard Time": "America/Los_Angeles",
            "Venezuela Standard Time": "America/Caracas",
            "SA Western Standard Time": "America/La_Paz",
            "Romance Standard Time": "Europe/Madrid",
            "GMT Standard Time": "Europe/London",
            "W. Europe Standard Time": "Europe/Berlin",
        }
        if win_tz in win_to_iana:
            return win_to_iana[win_tz]
    except Exception:
        pass
    return "America/Bogota"


def _local_offset():
    """Devuelve el offset UTC del sistema como string ISO, ej: '-05:00'."""
    try:
        off = datetime.now().astimezone().strftime("%z")  # ej: '-0500'
        if off and len(off) == 5:
            return f"{off[:3]}:{off[3:]}"
    except Exception:
        pass
    return "-05:00"


def _get_service():
    """Obtiene el servicio autenticado de Google Calendar."""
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
            creds = flow.run_local_server(port=8091, open_browser=True, prompt="consent")
            TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    service = build("calendar", "v3", credentials=creds)
    return service, None


def _parse_datetime(dt_str):
    """Intenta parsear una fecha/hora en varios formatos comunes."""
    if not dt_str:
        return None
    dt_str = dt_str.strip()
    formats = [
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d %H:%M",
        "%d/%m/%Y %H:%M",
        "%d-%m-%Y %H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(dt_str, fmt)
        except ValueError:
            continue
    # Intentar ISO con Z
    try:
        return datetime.fromisoformat(dt_str.replace("Z", "+00:00").replace("z", "+00:00"))
    except Exception:
        pass
    return None


def google_calendar(parameters: dict, player=None) -> str:
    """Punto de entrada principal para la herramienta de Google Calendar."""
    action = parameters.get("action", "list")

    with _lock:
        service, err = _get_service()
    if err:
        return err

    try:
        if action == "list":
            return _list_events(service, parameters)
        elif action == "create":
            return _create_event(service, parameters)
        elif action == "edit":
            return _edit_event(service, parameters)
        elif action == "delete":
            return _delete_event(service, parameters)
        else:
            return f"Accion '{action}' no reconocida. Usa: list, create, edit, delete."
    except Exception as e:
        return f"Error en Google Calendar: {e}"


def _list_events(service, params):
    days = int(params.get("days_ahead", 7))
    tz = _get_timezone()
    # Usar la hora actual del sistema (con offset) en lugar de utcnow sin marcar
    _now_local = datetime.now().astimezone()
    now = _now_local.isoformat()
    time_max = (_now_local + timedelta(days=days)).isoformat()

    events_result = service.events().list(
        calendarId="primary",
        timeMin=now,
        timeMax=time_max,
        maxResults=15,
        singleEvents=True,
        orderBy="startTime",
        timeZone=tz,
    ).execute()
    events = events_result.get("items", [])

    if not events:
        return f"No hay eventos en los proximos {days} dias."

    lines = [f"Proximos eventos ({days} dias):"]
    for ev in events:
        start = ev["start"].get("dateTime", ev["start"].get("date", ""))
        end = ev["end"].get("dateTime", ev["end"].get("date", ""))
        # Formatear bonito
        try:
            dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
            start_str = dt.strftime("%d/%m %H:%M")
        except Exception:
            start_str = start[:16]
        summary = ev.get("summary", "(sin titulo)")
        location = ev.get("location", "")
        loc_str = f" @ {location}" if location else ""
        lines.append(f"  [{ev['id'][:8]}] {start_str} — {summary}{loc_str}")
    return "\n".join(lines)


def _create_event(service, params):
    summary = params.get("summary", "")
    if not summary:
        return "Necesito al menos el titulo del evento (summary)."
    start_str = params.get("start", "")
    if not start_str:
        return "Necesito la fecha/hora de inicio (start). Ej: '2025-01-15 14:00' o '15/01/2025 14:00'."

    start_dt = _parse_datetime(start_str)
    if not start_dt:
        return f"No pude interpretar la fecha '{start_str}'. Usa formato YYYY-MM-DD HH:MM o DD/MM/YYYY HH:MM."

    end_str = params.get("end", "")
    if end_str:
        end_dt = _parse_datetime(end_str)
        if not end_dt:
            end_dt = start_dt + timedelta(hours=1)
    else:
        end_dt = start_dt + timedelta(hours=1)

    tz = _get_timezone()
    event = {
        "summary": summary,
        "start": {"dateTime": start_dt.isoformat(), "timeZone": tz},
        "end": {"dateTime": end_dt.isoformat(), "timeZone": tz},
    }
    desc = params.get("description", "")
    if desc:
        event["description"] = desc
    loc = params.get("location", "")
    if loc:
        event["location"] = loc

    created = service.events().insert(calendarId="primary", body=event).execute()
    return (
        f"Evento creado: '{summary}' el {start_dt.strftime('%d/%m/%Y %H:%M')}. "
        f"ID: {created['id'][:8]}"
    )


def _edit_event(service, params):
    event_id = params.get("event_id", "")
    if not event_id:
        return "Necesito el event_id del evento a editar. Usa action=list primero."

    full_id = _resolve_event_id(service, event_id)
    if not full_id:
        return f"No encontre un evento con id '{event_id}'."

    event = service.events().get(calendarId="primary", eventId=full_id).execute()

    # Actualizar campos que se proporcionaron
    if params.get("summary"):
        event["summary"] = params["summary"]
    if params.get("description"):
        event["description"] = params["description"]
    if params.get("location"):
        event["location"] = params["location"]
    if params.get("start"):
        dt = _parse_datetime(params["start"])
        if dt:
            tz = _get_timezone()
            event["start"] = {"dateTime": dt.isoformat(), "timeZone": tz}
    if params.get("end"):
        dt = _parse_datetime(params["end"])
        if dt:
            tz = _get_timezone()
            event["end"] = {"dateTime": dt.isoformat(), "timeZone": tz}

    service.events().update(calendarId="primary", eventId=full_id, body=event).execute()
    return f"Evento '{event.get('summary', '')}' actualizado."


def _delete_event(service, params):
    event_id = params.get("event_id", "")
    if not event_id:
        return "Necesito el event_id del evento a eliminar. Usa action=list primero."

    full_id = _resolve_event_id(service, event_id)
    if not full_id:
        return f"No encontre un evento con id '{event_id}'."

    service.events().delete(calendarId="primary", eventId=full_id).execute()
    return "Evento eliminado."


def _resolve_event_id(service, partial_id):
    """Resuelve un ID parcial al ID completo del evento."""
    if len(partial_id) > 12:
        return partial_id
    # Buscar en los proximos eventos
    _now_local = datetime.now().astimezone()
    now = _now_local.isoformat()
    time_max = (_now_local + timedelta(days=60)).isoformat()
    events_result = service.events().list(
        calendarId="primary", timeMin=now, timeMax=time_max,
        maxResults=30, singleEvents=True, orderBy="startTime"
    ).execute()
    for ev in events_result.get("items", []):
        if ev["id"].startswith(partial_id):
            return ev["id"]
    return None
