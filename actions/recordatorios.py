"""recordatorios.py — Recordatorios y alarmas persistentes.

Se dispara en un momento exacto (fecha + hora) y hace que CYRA avise al usuario
por voz y con un sonido. Se soportan expresiones naturales como 'en 5 minutos',
'en 2 horas', 'mañana a las 10', 'el lunes a las 9', etc.

- RECORDATORIO (kind=reminder): al sonar, CYRA solo avisa el mensaje.
- ALARMA (kind=alarm): al sonar, suena el tono y CYRA ejecuta una instrucción
  (decir la hora, noticias, abrir apps, YouTube...) guardada en 'action_prompt'.

El almacenamiento está SEPARADO por tipo, dentro de la carpeta `datos/`:
  - `datos/recordatorios.json`  -> recordatorios
  - `datos/alarmas.json`        -> alarmas

Sobreviven a los reinicios: un runner en segundo plano los revisa cada pocos seg.
"""
import json
import re
import threading
import time
import uuid
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
REM_DIR = BASE_DIR / "datos"
REM_PATH = REM_DIR / "recordatorios.json"   # solo recordatorios (kind=reminder)
ALARM_PATH = REM_DIR / "alarmas.json"       # solo alarmas (kind=alarm)

_lock = threading.Lock()

_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
_DIAS_NORM = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
_MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
_MESES_NORM = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
               "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _quitar_tildes(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    )


# ══════════════════════════════════════════════════════════════════════
#  Parseo de fecha/hora en lenguaje natural  ->  datetime
# ══════════════════════════════════════════════════════════════════════

def _parse_hora(texto: str, base_date):
    """Extrae una hora del texto ('a las 10', 'a las 3 de la tarde', '22:30').

    Devuelve (hour, minute) o None si no hay hora explícita.
    """
    t = texto
    # Detectar sufijo mañana/tarde/noche para am/pm
    pm = any(p in t for p in ("de la tarde", "de la noche", "pm", "p.m"))
    am = any(p in t for p in ("de la manana", "de la mañana", "am", "a.m", "de la madrugada"))

    # 'a las 10:30' / '10:30' / 'a las 10' / 'a las 3'
    m = re.search(r"(?:a\s+la[s]?\s+)?(\d{1,2})(?::(\d{2}))?\s*(?:h|hrs|horas)?", t)
    # Preferir un patrón que venga tras "las"/"la" para evitar capturar números sueltos
    m2 = re.search(r"\bla[s]?\s+(\d{1,2})(?::(\d{2}))?", t)
    if m2:
        m = m2
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2)) if m.group(2) else 0
    if hour > 23 or minute > 59:
        return None
    # Ajuste am/pm
    if pm and hour < 12:
        hour += 12
    if am and hour == 12:
        hour = 0
    return (hour, minute)


def _resolver_fecha_base(t: str):
    """Resuelve la parte de FECHA del texto a un objeto date. Devuelve (date, encontrada)."""
    hoy = datetime.now().date()

    if "pasado manana" in t:
        return (hoy + timedelta(days=2), True)
    if "manana" in t:
        return (hoy + timedelta(days=1), True)
    if "hoy" in t or "esta noche" in t or "esta tarde" in t:
        return (hoy, True)

    # "el 11 de julio" / "11 de julio de 2026"
    m = re.search(r"(\d{1,2})\s+(?:de\s+)?([a-z]+)(?:\s+(?:de\s+)?(\d{4}))?", t)
    if m and m.group(2) in _MESES_NORM:
        dia = int(m.group(1))
        idx = _MESES_NORM.index(m.group(2)) + 1
        anio = int(m.group(3)) if m.group(3) else hoy.year
        try:
            cand = datetime(anio, idx, dia).date()
            if not m.group(3) and cand < hoy:
                cand = datetime(anio + 1, idx, dia).date()
            return (cand, True)
        except ValueError:
            pass

    # ISO / numérico dentro del texto
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        try:
            return (datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date(), True)
        except ValueError:
            pass

    # Día de la semana: próxima ocurrencia
    for idx, dia in enumerate(_DIAS_NORM):
        if re.search(rf"\b{dia}\b", t):
            delta = (idx - hoy.weekday()) % 7
            if delta == 0:
                delta = 7
            return (hoy + timedelta(days=delta), True)

    return (hoy, False)


def resolver_datetime(texto: str, hora_param: str = "") -> datetime | None:
    """Convierte una expresión natural a un datetime concreto.

    Soporta: 'en N segundos/minutos/horas', 'en 1 hora y 30 minutos',
    'mañana a las 10', 'hoy a las 22:00', 'a las 15:30', 'el lunes a las 9',
    '11 de julio a las 8', ISO. `hora_param` es una hora HH:MM opcional aparte.
    Devuelve None si no logra interpretarlo.
    """
    if not texto and not hora_param:
        return None
    t = _quitar_tildes((texto or "").strip().lower())
    ahora = datetime.now()

    # Expresiones especiales de duración (antes del mapeo genérico).
    t = t.replace("media hora", "30 minutos").replace("medio hora", "30 minutos")
    t = t.replace("un cuarto de hora", "15 minutos").replace("cuarto de hora", "15 minutos")
    t = t.replace("hora y media", "90 minutos")

    # Normalizar números escritos con palabras a dígitos ('un minuto' -> '1 minuto').
    _palabras_num = {
        "un": "1", "una": "1", "uno": "1", "dos": "2", "tres": "3", "cuatro": "4",
        "cinco": "5", "seis": "6", "siete": "7", "ocho": "8", "nueve": "9",
        "diez": "10", "once": "11", "doce": "12", "quince": "15", "veinte": "20",
        "treinta": "30",
    }
    _t_tokens = t.split()
    t = " ".join(_palabras_num.get(w, w) for w in _t_tokens)

    # ── Duraciones relativas: "en X ..." ──
    if t.startswith("en ") or "dentro de" in t:
        total = timedelta()
        encontrado = False
        for val, unit in re.findall(r"(\d+)\s*(segundo|seg|minuto|min|hora|hr|dia|semana)", t):
            n = int(val)
            encontrado = True
            if unit.startswith("seg"):
                total += timedelta(seconds=n)
            elif unit.startswith("min"):
                total += timedelta(minutes=n)
            elif unit.startswith("h"):
                total += timedelta(hours=n)
            elif unit.startswith("dia"):
                total += timedelta(days=n)
            elif unit.startswith("semana"):
                total += timedelta(weeks=n)
        if encontrado:
            return ahora + total

    # ── Fecha + hora ──
    fecha, fecha_encontrada = _resolver_fecha_base(t)

    # Hora: primero el parámetro explícito HH:MM, luego el texto
    hm = None
    if hora_param and re.fullmatch(r"\d{1,2}:\d{2}", hora_param.strip()):
        h, mi = hora_param.strip().split(":")
        hm = (int(h), int(mi))
    if hm is None:
        hm = _parse_hora(t, fecha)

    if hm is None:
        # Sin hora explícita: si había fecha, usar 9:00 por defecto; si no, no se puede.
        if not fecha_encontrada:
            return None
        hm = (9, 0)

    dt = datetime(fecha.year, fecha.month, fecha.day, hm[0], hm[1], 0)

    # Si no se especificó fecha y la hora ya pasó hoy, pasar a mañana
    if not fecha_encontrada and dt <= ahora:
        dt += timedelta(days=1)

    return dt


# ══════════════════════════════════════════════════════════════════════
#  Persistencia
# ══════════════════════════════════════════════════════════════════════

def _read_file(path: Path) -> list:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_file(path: Path, items: list) -> None:
    try:
        REM_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(items, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception as e:
        print(f"[Recordatorios] Error al guardar {path.name}: {e}")


def _migrar_si_hace_falta():
    """Migra alarmas antiguas guardadas en recordatorios.json a alarmas.json."""
    rem = _read_file(REM_PATH)
    if not any(r.get("kind") == "alarm" for r in rem):
        return
    solo_rem = [r for r in rem if r.get("kind") != "alarm"]
    alarmas_viejas = [r for r in rem if r.get("kind") == "alarm"]
    alarmas = _read_file(ALARM_PATH)
    ids = {a.get("id") for a in alarmas}
    for a in alarmas_viejas:
        # Quitar campos obsoletos (sound) de versiones anteriores.
        a.pop("sound", None)
        if a.get("id") not in ids:
            alarmas.append(a)
    _write_file(REM_PATH, solo_rem)
    _write_file(ALARM_PATH, alarmas)


def _load() -> list:
    """Carga TODOS los elementos (recordatorios + alarmas) unificados."""
    with _lock:
        _migrar_si_hace_falta()
        return _read_file(REM_PATH) + _read_file(ALARM_PATH)


def _save(items: list) -> None:
    """Guarda separando por tipo: recordatorios en un archivo, alarmas en otro."""
    with _lock:
        recordatorios_l = [r for r in items if r.get("kind") != "alarm"]
        alarmas_l = [r for r in items if r.get("kind") == "alarm"]
        _write_file(REM_PATH, recordatorios_l)
        _write_file(ALARM_PATH, alarmas_l)


def _ordenar(items: list) -> list:
    """Ordena por momento de disparo (más próximo primero); disparados al final."""
    def clave(r):
        return (bool(r.get("fired")), r.get("trigger_at", "") or "9999")
    return sorted(items, key=clave)


# ══════════════════════════════════════════════════════════════════════
#  Formateo legible
# ══════════════════════════════════════════════════════════════════════

def _formatear_hora_12h(dt: datetime) -> str:
    h = dt.hour
    sufijo = "am" if h < 12 else "pm"
    h12 = h % 12
    if h12 == 0:
        h12 = 12
    if dt.minute == 0:
        return f"{h12} {sufijo}"
    return f"{h12}:{dt.minute:02d} {sufijo}"


def _etiqueta_cuando(dt: datetime) -> str:
    """Ej: 'hoy a las 9 pm', 'mañana a las 10 am', 'el sábado 11 de julio a las 8 am'."""
    hoy = datetime.now().date()
    delta = (dt.date() - hoy).days
    hora_txt = f"a las {_formatear_hora_12h(dt)}"
    if delta == 0:
        return f"hoy {hora_txt}"
    if delta == 1:
        return f"mañana {hora_txt}"
    dia_sem = _DIAS[dt.weekday()]
    fecha_exacta = f"{dt.day} de {_MESES[dt.month - 1]}"
    if 2 <= delta <= 7:
        return f"el próximo {dia_sem} {fecha_exacta} {hora_txt}"
    return f"el {dia_sem} {fecha_exacta} {hora_txt}"


def _resumen(r: dict) -> str:
    msg = r.get("message", "(sin descripción)")
    try:
        dt = datetime.fromisoformat(r.get("trigger_at", ""))
        cuando = _etiqueta_cuando(dt)
    except Exception:
        cuando = ""
    tipo = "alarma" if r.get("kind") == "alarm" else "recordatorio"
    rec = ""
    recur = r.get("recurrence")
    if recur == "daily":
        rec = " (cada día)"
    elif recur == "weekly":
        rec = " (cada semana)"
    elif recur == "weekdays":
        dias = r.get("weekdays") or []
        nombres = [_DIAS[d] for d in sorted(set(dias)) if 0 <= d <= 6]
        if nombres:
            rec = " (cada " + ", ".join(nombres) + ")"
    if cuando:
        return f"{tipo}: '{msg}' — {cuando}{rec}"
    return f"{tipo}: '{msg}'{rec}"


# ══════════════════════════════════════════════════════════════════════
#  CRUD
# ══════════════════════════════════════════════════════════════════════

def _norm_weekdays(weekdays) -> list:
    """Normaliza la lista de días (0=lunes..6=domingo), únicos y ordenados."""
    if not weekdays:
        return []
    try:
        return sorted(set(int(d) for d in weekdays if 0 <= int(d) <= 6))
    except Exception:
        return []


def _parse_weekdays_texto(texto: str) -> list:
    """Convierte nombres de días en español a índices (0=lunes..6=domingo).

    Acepta 'lunes, miércoles y viernes', 'lun mié vie', 'entre semana', 'fin de
    semana', 'todos los días', etc.
    """
    t = _quitar_tildes((texto or "").lower())
    if not t:
        return []
    if "entre semana" in t or "dias laborales" in t or "laborables" in t:
        return [0, 1, 2, 3, 4]
    if "fin de semana" in t or "finde" in t:
        return [5, 6]
    if "todos los dias" in t or "diario" in t or "cada dia" in t:
        return [0, 1, 2, 3, 4, 5, 6]
    dias = []
    for idx, nombre in enumerate(_DIAS_NORM):
        # Emparejar por prefijo de 3 letras (lun, mar, mie...) o nombre completo.
        if nombre in t or nombre[:3] in t:
            dias.append(idx)
    return sorted(set(dias))


def crear_recordatorio(message: str, when: str = "", time_param: str = "",
                       kind: str = "reminder", recurrence: str = "none",
                       action_prompt: str = "", weekdays=None,
                       trigger_at_iso: str = "", alarm_sound: str = "pulse",
                       alarm_sound_path: str = "") -> dict | None:
    """Crea y persiste un recordatorio/alarma. Devuelve el objeto o None si la fecha es inválida.

    - reminder: al sonar, CYRA anuncia `message`.
    - alarm: al sonar, suena el tono y CYRA ejecuta `action_prompt` con sus
      herramientas (decir la hora, noticias, abrir apps, YouTube, etc.).

    recurrence: none | daily | weekly | weekdays. Si es 'weekdays', `weekdays` es
    una lista de enteros 0=lunes .. 6=domingo con los días a repetir.

    trigger_at_iso: si se da, fija el instante exacto directamente (ISO), sin
    interpretar `when` (lo usa la interfaz, evita placeholders en el pasado).
    """
    if trigger_at_iso:
        try:
            dt = datetime.fromisoformat(trigger_at_iso)
        except Exception:
            return None
    else:
        dt = resolver_datetime(when or "", time_param or "")
    if dt is None:
        return None
    wd = _norm_weekdays(weekdays)
    rec = recurrence if recurrence in ("daily", "weekly", "weekdays") else "none"
    if rec == "weekdays" and not wd:
        rec = "none"
    item = {
        "id": uuid.uuid4().hex[:12],
        "message": (message or "").strip(),
        "trigger_at": dt.replace(microsecond=0).isoformat(),
        "kind": "alarm" if str(kind).lower() == "alarm" else "reminder",
        "recurrence": rec,
        "weekdays": wd,
        "action_prompt": (action_prompt or "").strip(),
        "alarm_sound": (alarm_sound or "pulse").strip(),
        "alarm_sound_path": (alarm_sound_path or "").strip(),
        "enabled": True,   # activada; se puede desactivar sin borrarla
        "fired": False,
        "created_at": datetime.now().isoformat(),
    }
    items = _load()
    items.append(item)
    _save(items)
    return item


def set_enabled(rem_id: str, enabled: bool) -> dict | None:
    """Activa o desactiva una alarma/recordatorio sin eliminarlo.

    Al reactivar una alarma de una sola vez que ya sonó (o cuya hora ya pasó),
    se reprograma automáticamente al próximo momento válido.
    """
    items = _load()
    encontrado = None
    for r in items:
        if r.get("id") == rem_id:
            encontrado = r
            break
    if not encontrado:
        return None
    encontrado["enabled"] = bool(enabled)
    if enabled:
        # Reactivar: si ya sonó o la hora pasó, reprogramar al futuro.
        encontrado["fired"] = False
        try:
            dt = datetime.fromisoformat(encontrado.get("trigger_at", ""))
            if dt <= datetime.now():
                nuevo = _reprogramar_futuro(encontrado, dt)
                if nuevo is not None:
                    encontrado["trigger_at"] = nuevo.replace(microsecond=0).isoformat()
        except Exception:
            pass
    _save(items)
    return encontrado


def _reprogramar_futuro(item: dict, dt: datetime):
    """Devuelve el próximo datetime futuro para reactivar una alarma vencida.

    - Con recurrencia: usa la lógica de recurrencia hasta pasar el momento actual.
    - Sin recurrencia: mueve a hoy/mañana conservando la hora.
    """
    ahora = datetime.now()
    rec = item.get("recurrence", "none")
    if rec in ("daily", "weekly", "weekdays"):
        cur = dt
        for _ in range(60):  # límite de seguridad
            nxt = _siguiente_disparo(item, cur)
            if nxt is None:
                break
            if nxt > ahora:
                return nxt
            cur = nxt
        return None
    # Sin recurrencia: misma hora, hoy si aún no pasó, si no mañana.
    candidato = dt.replace(year=ahora.year, month=ahora.month, day=ahora.day)
    if candidato <= ahora:
        candidato += timedelta(days=1)
    return candidato


def editar_recordatorio(rem_id: str, message: str = None, when: str = None,
                        time_param: str = None, recurrence: str = None) -> dict | None:
    items = _load()
    encontrado = None
    for r in items:
        if r.get("id") == rem_id:
            encontrado = r
            break
    if not encontrado:
        return None
    if message is not None and str(message).strip():
        encontrado["message"] = str(message).strip()
    if when is not None or (time_param is not None and str(time_param).strip()):
        dt = resolver_datetime(when or "", time_param or "")
        if dt is not None:
            encontrado["trigger_at"] = dt.replace(microsecond=0).isoformat()
            encontrado["fired"] = False  # reprogramado
    if recurrence is not None and recurrence in ("daily", "weekly", "none"):
        encontrado["recurrence"] = recurrence
    _save(items)
    return encontrado


def editar_recordatorio_exacto(rem_id: str, message: str = None,
                               trigger_at_iso: str = None, recurrence: str = None,
                               kind: str = None, action_prompt: str = None,
                               weekdays=None, alarm_sound: str = None,
                               alarm_sound_path: str = None) -> dict | None:
    """Edición directa desde la interfaz con fecha/hora ya en ISO (input date+time)."""
    items = _load()
    encontrado = None
    for r in items:
        if r.get("id") == rem_id:
            encontrado = r
            break
    if not encontrado:
        return None
    if message is not None and str(message).strip():
        encontrado["message"] = str(message).strip()
    if trigger_at_iso:
        try:
            dt = datetime.fromisoformat(trigger_at_iso)
            encontrado["trigger_at"] = dt.replace(microsecond=0).isoformat()
            encontrado["fired"] = False
        except Exception:
            pass
    if weekdays is not None:
        encontrado["weekdays"] = _norm_weekdays(weekdays)
    if recurrence is not None and recurrence in ("daily", "weekly", "weekdays", "none"):
        rec = recurrence
        if rec == "weekdays" and not encontrado.get("weekdays"):
            rec = "none"
        encontrado["recurrence"] = rec
    if kind is not None and str(kind).lower() in ("alarm", "reminder"):
        encontrado["kind"] = str(kind).lower()
    if action_prompt is not None:
        encontrado["action_prompt"] = str(action_prompt).strip()
    if alarm_sound is not None:
        encontrado["alarm_sound"] = str(alarm_sound or "pulse").strip()
    if alarm_sound_path is not None:
        encontrado["alarm_sound_path"] = str(alarm_sound_path or "").strip()
    _save(items)
    return encontrado


def eliminar_recordatorio(rem_id: str) -> dict | None:
    items = _load()
    eliminado = None
    nuevos = []
    for r in items:
        if r.get("id") == rem_id and eliminado is None:
            eliminado = r
            continue
        nuevos.append(r)
    if eliminado:
        _save(nuevos)
    return eliminado


def _ordenar_lista(items: list) -> list:
    """Ordena: activas y próximas primero; desactivadas al final."""
    def clave(r):
        # (desactivada?, ya sonó?, momento)
        return (r.get("enabled") is False, bool(r.get("fired")),
                r.get("trigger_at", "") or "9999")
    return sorted(items, key=clave)


def listar_pendientes() -> list:
    # Recordatorios: mostrar solo los que aún no han sonado (comportamiento previo).
    return _ordenar([r for r in _load()
                     if r.get("kind", "reminder") != "alarm" and not r.get("fired")])


def listar_pendientes_por_tipo(kind: str) -> list:
    """Lista de un tipo. Las ALARMAS se muestran SIEMPRE (activas y desactivadas)
    para poder reactivarlas; los recordatorios solo mientras estén pendientes."""
    k = "alarm" if str(kind).lower() == "alarm" else "reminder"
    if k == "alarm":
        return _ordenar_lista([r for r in _load() if r.get("kind") == "alarm"])
    return _ordenar([r for r in _load()
                     if r.get("kind", "reminder") == "reminder" and not r.get("fired")])




# ══════════════════════════════════════════════════════════════════════
#  Herramienta (para la IA)
# ══════════════════════════════════════════════════════════════════════

def recordatorios(parameters: dict, player=None) -> str:
    """Gestiona recordatorios y alarmas. Acciones: list | add | edit | delete."""
    action = str(parameters.get("action", "list")).lower().strip()

    if action in ("list", "read", "leer", "listar"):
        kind_param = str(parameters.get("kind", "")).strip().lower()
        if kind_param == "alarm":
            pend = listar_pendientes_por_tipo("alarm")
        elif kind_param == "reminder":
            pend = listar_pendientes_por_tipo("reminder")
        else:
            # Incluir TODOS (recordatorios + alarmas)
            al = [r for r in _load() if not r.get("fired") or r.get("kind") == "alarm"]
            pend = _ordenar_lista(al)

        if not pend:
            return "No tienes recordatorios ni alarmas pendientes o programadas, señor."
        lineas = [f"Tienes {len(pend)} elemento(s) entre recordatorios y alarmas:"]
        for i, r in enumerate(pend, 1):
            lineas.append(f"{i}. {_resumen(r)}")
        return "\n".join(lineas)

    if action in ("add", "create", "crear", "nuevo", "agregar", "set"):
        message = str(parameters.get("message", "") or parameters.get("description", "")).strip()
        when = str(parameters.get("when", "") or parameters.get("date", "")).strip()
        time_param = str(parameters.get("time", "")).strip()
        kind = str(parameters.get("kind", "reminder")).strip().lower()
        recurrence = str(parameters.get("recurrence", "none")).strip().lower()
        action_prompt = str(parameters.get("action_prompt", "")).strip()
        weekdays = parameters.get("weekdays", None)
        # Aceptar días como texto: 'lunes,miercoles' o lista de nombres.
        if isinstance(weekdays, str):
            weekdays = _parse_weekdays_texto(weekdays)
        elif isinstance(weekdays, list) and weekdays and isinstance(weekdays[0], str):
            weekdays = _parse_weekdays_texto(",".join(weekdays))
        # Para una alarma, si no hay action_prompt explícito, usar el message como instrucción.
        if kind == "alarm" and not action_prompt and message:
            action_prompt = message
        if not message and action_prompt:
            message = action_prompt
        if not message:
            return "¿Qué quieres que te recuerde o qué debe hacer la alarma, señor?"
        if not when and not time_param:
            return "¿Para cuándo lo programo, señor? (ej: en 5 minutos, mañana a las 10)"
        item = crear_recordatorio(message, when, time_param, kind, recurrence, action_prompt, weekdays)
        if item is None:
            return ("No pude entender la fecha u hora, señor. "
                    "Prueba con algo como 'en 10 minutos', 'hoy a las 9 de la noche' o 'mañana a las 8'.")
        cuando = _etiqueta_cuando(datetime.fromisoformat(item["trigger_at"]))
        tipo = "Alarma" if item["kind"] == "alarm" else "Recordatorio"
        if player:
            try:
                player.write_log(f"[{tipo}] creado: {message} — {cuando}")
                player._eval_js("if(window.recargarRecordatorios) window.recargarRecordatorios();")
            except Exception:
                pass
        return f"{tipo} programado: '{message}', {cuando}."

    if action in ("edit", "editar", "update", "actualizar", "modificar"):
        rem_id = str(parameters.get("id", "") or parameters.get("task_id", "")).strip()
        message = parameters.get("new_message", None) or parameters.get("message", None)
        when = parameters.get("when", None) or parameters.get("date", None)
        time_param = parameters.get("time", None)
        recurrence = parameters.get("recurrence", None)
        items = _load()
        # Si no hay id, buscar por coincidencia de texto
        if not rem_id:
            busca = str(parameters.get("message", "")).strip().lower()
            for r in items:
                if busca and busca in r.get("message", "").lower():
                    rem_id = r.get("id")
                    break
        if not rem_id:
            return "No encontré ese recordatorio para editar, señor."
        r = editar_recordatorio(rem_id, message=message, when=when,
                                time_param=time_param, recurrence=recurrence)
        if r is None:
            return "No encontré ese recordatorio, señor."
        if player:
            try:
                player._eval_js("if(window.recargarRecordatorios) window.recargarRecordatorios();")
            except Exception:
                pass
        return f"Recordatorio actualizado: {_resumen(r)}."

    if action in ("delete", "eliminar", "borrar", "remove", "cancel", "cancelar"):
        rem_id = str(parameters.get("id", "") or parameters.get("task_id", "")).strip()
        busca = str(parameters.get("message", "")).strip().lower()
        items = _load()
        if not rem_id and busca:
            for r in items:
                if busca in r.get("message", "").lower():
                    rem_id = r.get("id")
                    break
        if not rem_id:
            return "No encontré ese recordatorio para eliminar, señor."
        elim = eliminar_recordatorio(rem_id)
        if not elim:
            return "No encontré ese recordatorio, señor."
        if player:
            try:
                player._eval_js("if(window.recargarRecordatorios) window.recargarRecordatorios();")
            except Exception:
                pass
        return f"Recordatorio eliminado: '{elim.get('message')}'."

    return f"Acción de recordatorios '{action}' no soportada."


def eliminar_recordatorio(rem_id: str) -> dict | None:
    items = _load()
    eliminado = None
    nuevos = []
    for r in items:
        if r.get("id") == rem_id and eliminado is None:
            eliminado = r
            continue
        nuevos.append(r)
    if eliminado:
        _save(nuevos)
    return eliminado


def _ordenar_lista(items: list) -> list:
    """Ordena: activas y próximas primero; desactivadas al final."""
    def clave(r):
        # (desactivada?, ya sonó?, momento)
        return (r.get("enabled") is False, bool(r.get("fired")),
                r.get("trigger_at", "") or "9999")
    return sorted(items, key=clave)


def _reproducir_archivo_alarma(path_value: str, max_seconds: int = 30) -> bool:
    """Reproduce MP3/WAV con MediaPlayer de Windows sin abrir una ventana."""
    try:
        import subprocess
        path = Path(path_value or "").resolve()
        allowed_root = (BASE_DIR / "config" / "alarm_sounds").resolve()
        if not path.is_file() or allowed_root not in path.parents:
            return False
        if path.suffix.lower() not in (".mp3", ".wav"):
            return False
        safe = str(path).replace("'", "''")
        max_seconds = max(2, min(int(max_seconds), 30))
        command = (
            "Add-Type -AssemblyName presentationCore; "
            "$p=New-Object System.Windows.Media.MediaPlayer; "
            f"$p.Open([uri]'{safe}'); Start-Sleep -Milliseconds 500; $p.Play(); "
            f"$limit=(Get-Date).AddSeconds({max_seconds}); "
            "while($p.Position -lt $p.NaturalDuration.TimeSpan -and (Get-Date) -lt $limit){Start-Sleep -Milliseconds 200}; "
            "$p.Stop(); $p.Close()"
        )
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", command],
            check=False, timeout=35, creationflags=flags,
        )
        return True
    except Exception:
        return False


def _reproducir_tono(alarma: bool = False, sound: str = "pulse", custom_path: str = "", preview: bool = False):
    """Reproduce el tono de aviso de CYRA, audible SIEMPRE (activo o inactivo).

    Usa winsound.Beep (tonos generados directamente que suenan aunque los sonidos
    del sistema estén desactivados). Las alarmas suenan bastante más tiempo que los
    recordatorios para asegurar que despierten/llamen la atención.
    """
    import winsound
    try:
        if alarma:
            if sound == "custom" and _reproducir_archivo_alarma(custom_path, 5 if preview else 30):
                return
            patterns = {
                "pulse":   ((880, 1047, 1319, 1047, 880, 1319), 145, 7),
                "crystal": ((1319, 1760, 2093, 1760), 220, 6),
                "radar":   ((660, 660, 990, 660, 1320), 180, 7),
                "classic": ((784, 988, 784, 988, 1175, 988), 210, 6),
                "deep":    ((330, 440, 330, 523, 392), 260, 6),
            }
            patron, duration, repeats = patterns.get(sound, patterns["pulse"])
            for _ in range(1 if preview else repeats):
                for freq in patron:
                    winsound.Beep(freq, duration)
                time.sleep(0.2)
        else:
            # Repique breve de recordatorio.
            for freq in (988, 1319, 988, 1319):
                winsound.Beep(freq, 200)
    except Exception:
        try:
            winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS)
        except Exception:
            pass


def _disparar(item: dict, inject_fn, player, CYRA=None):
    """Dispara un recordatorio o alarma que venció.

    Suena SIEMPRE (aunque CYRA esté inactivo/dormido/silenciado) y despierta a
    CYRA para que hable. Para RECORDATORIOS, CYRA anuncia el mensaje. Para
    ALARMAS, CYRA ejecuta la instrucción que el usuario dejó (decir la hora,
    noticias, abrir apps, reproducir YouTube, etc.) usando sus herramientas.
    """
    msg = item.get("message", "")
    es_alarma = item.get("kind") == "alarm"
    action_prompt = (item.get("action_prompt") or "").strip()

    # 1) Tono de aviso — SIEMPRE (las alarmas suenan más tiempo).
    alarm_sound = str(item.get("alarm_sound") or "pulse")
    alarm_sound_path = str(item.get("alarm_sound_path") or "")
    threading.Thread(
        target=_reproducir_tono,
        args=(es_alarma, alarm_sound, alarm_sound_path),
        daemon=True,
    ).start()

    # 2) Aviso visual en el log.
    if player:
        try:
            etiqueta = "ALARMA" if es_alarma else "RECORDATORIO"
            player.write_log(f"[{etiqueta}] {msg}")
        except Exception:
            pass

    # 3) Despertar a CYRA si está en suspensión, para que pueda hablar/actuar.
    if CYRA is not None:
        try:
            if getattr(CYRA, "is_sleeping", False):
                CYRA.is_sleeping = False
                if player:
                    try:
                        player.set_state("SPEAKING")
                    except Exception:
                        pass
        except Exception:
            pass

    # 4) Aviso/acción por voz inyectando en la sesión.
    if inject_fn is None:
        print("[Recordatorios] ⚠️ inject_fn es None: no se puede anunciar por voz.")
    if inject_fn:
        print(f"[Recordatorios] Inyectando aviso por voz ({'alarma' if es_alarma else 'recordatorio'})...")
        try:
            now_dt = datetime.now()
            hora_local_str = now_dt.strftime("%H:%M")
            hora_local_12h = now_dt.strftime("%I:%M %p").lstrip("0")
            time_context = f"La hora local actual exacta del sistema es {hora_local_str} ({hora_local_12h}). "

            if es_alarma:
                # Las alarmas usan action_prompt (o el nombre si no hay) como instrucción.
                instruccion = action_prompt or msg
                inject_fn(
                    f"[ALARMA PROGRAMADA] {time_context}"
                    "Ha sonado una alarma que el usuario programó. "
                    "Primero salúdalo brevemente indicando que es su alarma y mencionando la hora local si corresponde, "
                    "y luego atiende EXACTAMENTE esta petición usando tus herramientas si hace falta "
                    "(decir la hora local exacta indicada aquí, buscar y leer noticias del tema pedido, abrir aplicaciones, "
                    "reproducir un video o canción de YouTube, etc.). "
                    f"La petición del usuario es: '{instruccion}'."
                )
            elif action_prompt:
                # Recordatorio CON instrucción opcional: avisar y luego ejecutar la acción.
                inject_fn(
                    f"[RECORDATORIO PROGRAMADO] {time_context}"
                    f"Ha llegado el momento de un recordatorio que el usuario programó, sobre: '{msg}'. "
                    "Avísale de forma breve y natural y, además, atiende EXACTAMENTE esta petición usando tus herramientas "
                    f"si hace falta (decir la hora local, leer noticias de un tema, abrir aplicaciones, reproducir YouTube, etc.): '{action_prompt}'."
                )
            else:
                # Recordatorio simple: solo avisar.
                inject_fn(
                    f"[RECORDATORIO PROGRAMADO] {time_context}"
                    "Ha llegado el momento de un recordatorio que el usuario programó. "
                    f"Avísale de forma natural, directa y breve sobre lo siguiente: '{msg}'."
                )
        except Exception:
            pass


def _siguiente_disparo(item: dict, dt: datetime):
    """Calcula el próximo disparo según la recurrencia. None = no se repite.

    - daily: al día siguiente, misma hora.
    - weekly: a la semana siguiente, misma hora.
    - weekdays: al próximo día de la semana marcado en item['weekdays']
      (lista de enteros 0=lunes .. 6=domingo), misma hora.
    """
    rec = item.get("recurrence", "none")
    if rec == "daily":
        return dt + timedelta(days=1)
    if rec == "weekly":
        return dt + timedelta(weeks=1)
    if rec == "weekdays":
        dias = item.get("weekdays") or []
        dias = sorted(set(int(d) for d in dias if 0 <= int(d) <= 6))
        if not dias:
            return None
        # Buscar el próximo día marcado a partir del día siguiente.
        for i in range(1, 8):
            cand = dt + timedelta(days=i)
            if cand.weekday() in dias:
                return cand
        return None
    return None


def _loop_runner(inject_fn, speaking_fn, player, CYRA):
    """Revisa periódicamente los recordatorios y dispara los que vencen."""
    primera_ejecucion = True
    while True:
        try:
            ahora = datetime.now()
            items = _load()
            cambiado = False
            vencidos_offline = []
            for item in items:
                if item.get("fired"):
                    continue
                # Saltar los desactivados (siguen guardados pero no suenan).
                if item.get("enabled") is False:
                    continue
                try:
                    dt = datetime.fromisoformat(item.get("trigger_at", ""))
                except Exception:
                    continue

                if dt <= ahora:
                    segundos_pasados = (ahora - dt).total_seconds()
                    rec = item.get("recurrence", "none")

                    # Si venció hace más de 3 minutos (por ejemplo mientras CYRA estuvo apagada o durante el reinicio)
                    if segundos_pasados > 180 and primera_ejecucion:
                        if rec in ("daily", "weekly", "weekdays"):
                            # Reprogramar al futuro sin disparar retroactivamente todas juntas
                            proximo = _reprogramar_futuro(item, dt)
                            if proximo is not None:
                                item["trigger_at"] = proximo.replace(microsecond=0).isoformat()
                                print(f"[Recordatorios] Alarma recurrente '{item.get('message')}' vencida mientras CYRA estaba apagada. Reprogramada a {item['trigger_at']}")
                                cambiado = True
                        else:
                            # Sin recurrencia: marcar como vencido y desactivar sin disparar alarmas sonoras
                            item["fired"] = True
                            item["enabled"] = False
                            vencidos_offline.append(item.get("message", "Sin título"))
                            print(f"[Recordatorios] Recordatorio '{item.get('message')}' vencido mientras CYRA estaba apagada. Marcado como expirado.")
                            cambiado = True
                        continue

                    # Disparo normal en tiempo real o en la ventana reciente:
                    print(f"[Recordatorios] DISPARANDO {item.get('kind')} '{item.get('message')}' "
                          f"(id={item.get('id')}) programado para {item.get('trigger_at')}")
                    _disparar(item, inject_fn, player, CYRA)
                    # Recurrencia: reprogramar en vez de marcar como disparado.
                    proximo = _siguiente_disparo(item, dt)
                    if proximo is not None:
                        # Asegurar que el próximo disparo siempre esté en el futuro
                        while proximo <= ahora:
                            proximo_sig = _siguiente_disparo(item, proximo)
                            if proximo_sig is None:
                                break
                            proximo = proximo_sig
                        item["trigger_at"] = proximo.replace(microsecond=0).isoformat()
                    else:
                        # Sin recurrencia: marcar como sonada y DESACTIVAR (queda
                        # guardada en la lista para poder reactivarla luego).
                        item["fired"] = True
                        item["enabled"] = False
                    cambiado = True
                    # Espaciar avisos si varios vencen a la vez.
                    time.sleep(3)

            if vencidos_offline and player:
                try:
                    resumen_vencidos = f"Recordatorios vencidos mientras CYRA estuvo apagada: {', '.join(vencidos_offline)}"
                    player.write_log(f"[SYS] {resumen_vencidos}")
                except Exception:
                    pass

            if cambiado:
                _save(items)
                if player:
                    try:
                        player._eval_js("if(window.recargarRecordatorios) window.recargarRecordatorios();")
                    except Exception:
                        pass
            primera_ejecucion = False
        except Exception as e:
            print(f"[Recordatorios] Error en runner: {e}")
        time.sleep(10)


_runner_started = False

def start_runner(inject_fn=None, speaking_fn=None, player=None, CYRA=None) -> None:
    """Inicia el hilo que dispara los recordatorios. Idempotente."""
    global _runner_started
    if _runner_started:
        return
    _runner_started = True
    threading.Thread(
        target=_loop_runner,
        args=(inject_fn, speaking_fn, player, CYRA),
        daemon=True,
    ).start()
    print("[CYRA] Runner de recordatorios iniciado.")
