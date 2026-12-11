"""Morning brief: genera datos exactos (hora, fecha, saludo, ubicación) usando
la hora REAL del sistema, para que CYRA no invente la hora con su reloj UTC."""

import json
from pathlib import Path
from datetime import datetime

_BASE_DIR = Path(__file__).resolve().parent.parent
_CONFIG_PATH = _BASE_DIR / "config" / "api_keys.json"

_MESES = {
    1: "enero", 2: "febrero", 3: "marzo", 4: "abril", 5: "mayo", 6: "junio",
    7: "julio", 8: "agosto", 9: "septiembre", 10: "octubre", 11: "noviembre", 12: "diciembre",
}
_DIAS = {
    0: "lunes", 1: "martes", 2: "miércoles", 3: "jueves",
    4: "viernes", 5: "sábado", 6: "domingo",
}


def _saludo(hour: int) -> str:
    if 5 <= hour < 12:
        return "Buenos días"
    elif 12 <= hour < 19:
        return "Buenas tardes"
    else:
        return "Buenas noches"


def _hora_12h(now: datetime) -> str:
    """Devuelve la hora en formato 12h en español: '9:50 de la noche'."""
    h = now.hour
    m = now.minute
    sufijo = "de la mañana" if 5 <= h < 12 else \
             "de la tarde" if 12 <= h < 19 else \
             "de la noche" if h >= 19 else "de la madrugada"
    h12 = h % 12
    if h12 == 0:
        h12 = 12
    return f"{h12}:{m:02d} {sufijo}"


def morning_brief(parameters: dict, player=None) -> str:
    # Hora REAL del sistema operativo
    now = datetime.now().astimezone()

    saludo = _saludo(now.hour)
    hora_txt = _hora_12h(now)
    fecha_txt = f"{_DIAS.get(now.weekday(), '')} {now.day} de {_MESES.get(now.month, '')} de {now.year}"

    # Ubicación del usuario — se RECALCULA dinámicamente (el usuario puede viajar
    # con la computadora, así que no se usa una ciudad fija guardada).
    user_loc = ""
    try:
        from actions.geolocation import get_location_text
        user_loc = (get_location_text() or "").strip()
    except Exception:
        # Fallback: valor guardado en config si no hay internet o falla el módulo.
        try:
            cfg = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
            user_loc = (cfg.get("user_location") or "").strip()
        except Exception:
            pass

    loc_line = f" en {user_loc}" if user_loc else ""

    # Devolver datos EXACTOS para que CYRA los use sin inventar
    return (
        f"[DATOS EXACTOS DEL INFORME - usa EXACTAMENTE estos valores, NO inventes la hora]\n"
        f"Saludo correcto: {saludo}\n"
        f"Hora actual: son las {hora_txt}\n"
        f"Fecha: {fecha_txt}\n"
        f"Ubicación del usuario: {user_loc or 'no especificada'}\n"
        f"\n"
        f"Genera un informe matutino breve y natural que comience con '{saludo}, señor' "
        f"e incluya la hora ({hora_txt}) y la fecha ({fecha_txt}){loc_line}. "
        f"NO uses ninguna otra hora distinta a la indicada arriba."
    )


def already_briefed_today() -> bool:
    return False


def mark_briefed() -> None:
    pass
