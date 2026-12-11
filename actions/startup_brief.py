"""Informe exacto y no interactivo que CYRA presenta en cada arranque.

Respeta las preferencias del usuario guardadas en config/cyra_config.json
bajo la clave 'startup_routine'.

Obtiene datos REALES resueltos de:
- Hora actual y saludo
- Clima (Open-Meteo con coordenadas/ciudad local)
- Correos (Gmail API si está vinculado)
- Titulares de Noticias (Google News RSS con país configurado)
- Tareas y Recordatorios pendientes del día
- Oferta de profundizar en correos o noticias
"""

from __future__ import annotations

import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
from datetime import datetime
from pathlib import Path

# ---------------------------------------------------------------------------
# Resolvedores en paralelo con cache y timeout global
# ---------------------------------------------------------------------------

# Tiempo máximo total para resolver clima + noticias + correos + tareas.
# Cada llamada HTTP se aborta si supera este límite; mientras tanto, se
# emite el saludo inmediato para no demorar al usuario.
_BRIEF_TOTAL_TIMEOUT = 8.0

# Cache por fuente (5 minutos). Reduce la espera cuando el usuario
# pregunta "y el clima" minutos después del arranque.
_BRIEF_CACHE_TTL = 300.0
_brief_cache: dict[str, tuple[float, object]] = {}
_brief_cache_lock = threading.Lock()


def _cache_get(key: str):
    with _brief_cache_lock:
        item = _brief_cache.get(key)
        if not item:
            return None
        ts, value = item
        if time.monotonic() - ts > _BRIEF_CACHE_TTL:
            _brief_cache.pop(key, None)
            return None
        return value


def _cache_set(key: str, value) -> None:
    with _brief_cache_lock:
        _brief_cache[key] = (time.monotonic(), value)


def _resolve_with_timeout(callable_fn, key: str, default, timeout: float = _BRIEF_TOTAL_TIMEOUT):
    """Ejecuta un resolvedor con cache y timeout individual."""
    cached = _cache_get(key)
    if cached is not None:
        return cached
    pool = _SHARED_POOL
    fut = pool.submit(callable_fn)
    try:
        result = fut.result(timeout=timeout)
    except FutTimeout:
        result = default
    except Exception as exc:
        result = default
        try:
            if isinstance(default, str):
                result = f"{default}: {exc}" if default else f"error: {exc}"
        except Exception:
            pass
    else:
        if result not in (None, "", [], {}):
            _cache_set(key, result)
    return result


_SHARED_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="CYRA-brief")


# ---------------------------------------------------------------------------
# Utilidades de carga de configuración
# ---------------------------------------------------------------------------

def _greeting(hour: int) -> str:
    if 5 <= hour < 12:
        return "Buenos días"
    if 12 <= hour < 19:
        return "Buenas tardes"
    return "Buenas noches"


def _load_startup_routine() -> dict:
    """Lee las preferencias de la rutina de inicio desde cyra_config.json.
    Devuelve un dict con valores booleanos; todos True por defecto si no existe el archivo.
    """
    defaults = {
        "hora":        True,
        "clima":       True,
        "correos":     True,
        "noticias":    True,
        "tareas":      True,
        "profundizar": True,
    }
    try:
        root = Path(sys.executable).parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parent.parent
        config_dir = root / "config"
        cfg_path = config_dir / "cyra_config.json"
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            routine = cfg.get("startup_routine", {})
            if routine and isinstance(routine, dict):
                return {k: bool(routine.get(k, defaults[k])) for k in defaults}
    except Exception as exc:
        print(f"[startup_brief] Error leyendo preferencias: {exc}")
    return defaults


# ---------------------------------------------------------------------------
# Extracción de datos reales
# ---------------------------------------------------------------------------

def _mail_data() -> dict:
    try:
        from actions.gmail_control import get_startup_mail_summary
        return get_startup_mail_summary(limit=5)
    except Exception as exc:
        return {
            "ok": False,
            "connected": False,
            "unread_count": 0,
            "messages": [],
            "error": str(exc),
        }


def _weather_data() -> str:
    try:
        from actions.clima_panel import obtener_clima
        w = obtener_clima()
        if not w or not w.get("ok"):
            return "No se pudo obtener la información meteorológica actual."
        
        ciudad = w.get("ciudad") or "tu ubicación"
        # Simplificar dirección si es muy larga
        if "," in ciudad:
            partes = [p.strip() for p in ciudad.split(",") if p.strip()]
            if len(partes) >= 2:
                ciudad = f"{partes[0]}, {partes[1]}"
        
        temp = w.get("temp", "--")
        cond = w.get("condicion", "despejado")
        sens = w.get("sensacion")
        hum = w.get("humedad")
        
        pron = w.get("pronostico") or []
        hoy_pron = pron[0] if pron else {}
        t_max = hoy_pron.get("max")
        t_min = hoy_pron.get("min")
        
        res = f"En {ciudad} el cielo se encuentra {cond.lower()}, con una temperatura actual de {temp}°C"
        if sens is not None:
            res += f" (sensación térmica de {sens}°C)"
        if t_max is not None and t_min is not None:
            res += f", con una máxima esperada de {t_max}°C y mínima de {t_min}°C"
        if hum is not None:
            res += f" y humedad del {hum}%"
        res += "."
        return res
    except Exception as exc:
        return f"Clima no disponible: {exc}"


def _news_data() -> list[str]:
    try:
        from actions.noticias import obtener_noticias, load_news_preferences
        prefs = load_news_preferences()
        country = prefs.get("country") or "AR"
        items = obtener_noticias(country_code=country, category="general", limit=3)
        headlines = []
        for it in (items or [])[:3]:
            title = str(it.get("title") or "").strip()
            if title:
                # Quitar nombre del medio al final si viene con guion
                if " - " in title:
                    title = title.rsplit(" - ", 1)[0].strip()
                headlines.append(title)
        return headlines
    except Exception as exc:
        print(f"[startup_brief] Error al obtener noticias: {exc}")
        return []


def _tasks_data() -> list[str]:
    tasks_list = []
    try:
        # Recordatorios y alarmas pendientes
        from actions.recordatorios import listar_pendientes
        recs = listar_pendientes()
        for r in (recs or []):
            msg = str(r.get("message") or "").strip()
            if not msg:
                continue
            hora_txt = ""
            trig = str(r.get("trigger_at") or "").strip()
            if trig:
                try:
                    dt = datetime.fromisoformat(trig)
                    hora_txt = f" a las {dt.strftime('%H:%M')}"
                except Exception:
                    pass
            tipo = "Alarma" if r.get("kind") == "alarm" else "Recordatorio"
            tasks_list.append(f"{tipo}: {msg}{hora_txt}")
    except Exception:
        pass

    try:
        # Tareas
        from actions.tareas import _load as load_tareas
        tareas = load_tareas()
        for t in (tareas or []):
            desc = str(t.get("description") or t.get("desc") or "").strip()
            if desc:
                tasks_list.append(f"Tarea: {desc}")
    except Exception:
        pass

    return tasks_list[:5]


# ---------------------------------------------------------------------------
# Constructor del Brief de Inicio
# ---------------------------------------------------------------------------

def build_startup_brief() -> str:
    """Genera una instrucción con datos resueltos para que CYRA los lea fluidamente.

    Las 4 fuentes externas (clima, correos, noticias, tareas) se resuelven en
    paralelo con timeout global ``_BRIEF_TOTAL_TIMEOUT``. Si una fuente no
    responde a tiempo, se emite el resto del informe sin bloquear el saludo.
    Cada resultado se cachea durante ``_BRIEF_CACHE_TTL`` para acelerar
    reconsultas dentro de la misma sesión.
    """
    routine = _load_startup_routine()
    now = datetime.now().astimezone()
    greeting = _greeting(now.hour)

    sections: list[str] = []
    instructions: list[str] = []

    # 1. Saludo obligatorio
    sections.append(f"SALUDO OBLIGATORIO: {greeting}, señor.")

    # 2. Hora
    if routine.get("hora", True):
        hora_fmt = now.strftime("%H:%M")
        sections.append(f"HORA ACTUAL: Son exactamente las {hora_fmt}.")
        instructions.append("Menciona la hora actual tras el saludo.")
    else:
        instructions.append("NO menciones la hora; el usuario la desactivó.")

    # 2.5. Conocimiento de Obsidian (detección de notas nuevas al reiniciar)
    try:
        from actions.obsidian_indexer import check_and_start_startup_indexing
        from core.vault_knowledge import protect_vault
        obsidian_msg = "El conocimiento local del Vault se actualiza en segundo plano." if protect_vault() else check_and_start_startup_indexing()[0]
        if obsidian_msg:
            sections.append(f"CONOCIMIENTO DE OBSIDIAN ACTUALIZADO:\n{obsidian_msg}")
            instructions.append(
                "Informa de forma clara y elegante que has detectado nuevos archivos en Obsidian "
                "y que durante un breve momento vas a estar leyendo e indexando esa información en tu conocimiento."
            )
    except Exception as _obs_err:
        print(f"[STARTUP_BRIEF] Error verificando Obsidian: {_obs_err}")

    want_clima    = bool(routine.get("clima", True))
    want_correos  = bool(routine.get("correos", True))
    want_noticias = bool(routine.get("noticias", True))
    want_tareas   = bool(routine.get("tareas", True))

    # 3-6. Fuentes externas en paralelo con timeout individual.
    if any((want_clima, want_correos, want_noticias, want_tareas)):
        pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="CYRA-brief")
        futs: dict = {}
        if want_clima:
            futs["clima"] = pool.submit(_resolve_with_timeout, _weather_data, "clima",
                                        "Clima no disponible por ahora.")
        if want_correos:
            futs["correos"] = pool.submit(_resolve_with_timeout, _mail_data, "correos",
                                          {"ok": False, "connected": False, "unread_count": 0, "messages": []})
        if want_noticias:
            futs["noticias"] = pool.submit(_resolve_with_timeout, _news_data, "noticias",
                                           [])
        if want_tareas:
            futs["tareas"] = pool.submit(_resolve_with_timeout, _tasks_data, "tareas",
                                         [])

        # Espera global: si todas las fuentes pendientes ya están en cache
        # o terminaron rápido, se obtiene casi instantáneo; si están lentas,
        # el resultado parcial llega cuando cada una cumple su timeout.
        collected: dict = {}
        deadline = time.monotonic() + _BRIEF_TOTAL_TIMEOUT
        for key, fut in futs.items():
            remaining = max(0.05, deadline - time.monotonic())
            try:
                collected[key] = fut.result(timeout=remaining)
            except FutTimeout:
                collected[key] = None
            except Exception:
                collected[key] = None
        pool.shutdown(wait=False, cancel_futures=True)

    # 3. Clima
    if want_clima:
        clima_txt = locals().get("collected", {}).get("clima") if 'collected' in locals() else None
        if not clima_txt or not isinstance(clima_txt, str):
            clima_txt = "Clima no disponible por ahora."
        sections.append(f"CLIMA ACTUAL:\n{clima_txt}")
        instructions.append("Informa el reporte del clima de forma concisa y natural.")
    else:
        instructions.append("NO menciones el clima; el usuario lo desactivó.")

    # 4. Correos
    if want_correos:
        mail = locals().get("collected", {}).get("correos") or {
            "ok": False, "connected": False, "unread_count": 0, "messages": []
        }
        mail_lines: list[str] = []
        if not mail.get("connected"):
            mail_status = "Gmail todavía no está vinculado."
        elif not mail.get("ok"):
            mail_status = "No fue posible conectar con Gmail en este momento."
        else:
            unread = int(mail.get("unread_count", 0) or 0)
            if unread == 0:
                mail_status = "No hay correos nuevos sin leer en la bandeja principal."
            else:
                mail_status = f"Hay {unread} correo(s) nuevo(s) sin leer."
                for idx, msg in enumerate((mail.get("messages") or [])[:3], start=1):
                    snippet = str(msg.get("snippet") or "").strip()
                    mail_lines.append(
                        f"- Correo {idx}: De {msg.get('sender') or 'Desconocido'}, Asunto: {msg.get('subject') or 'Sin asunto'}. Resumen: {snippet or 'Sin vista previa'}"
                    )
        mail_details = "\n".join(mail_lines) if mail_lines else ""
        sections.append(f"CORREOS GMAIL:\n{mail_status}\n{mail_details}".strip())
        instructions.append("Informa los correos pendientes mencionando remitente y asunto de forma breve.")
    else:
        instructions.append("NO menciones correos ni Gmail; el usuario desactivó esta opción.")

    # 5. Noticias
    if want_noticias:
        titulares = locals().get("collected", {}).get("noticias") or []
        if titulares:
            noticias_txt = "\n".join([f"- {t}" for t in titulares[:3]])
            sections.append(f"TITULARES DE NOTICIAS:\n{noticias_txt}")
            instructions.append("Lee los titulares de las noticias destacadas de forma clara y dinámica.")
        else:
            sections.append("TITULARES DE NOTICIAS: Sin noticias disponibles en este momento.")
    else:
        instructions.append("NO menciones noticias ni titulares; el usuario desactivó esta opción.")

    # 6. Tareas y recordatorios
    if want_tareas:
        tareas = locals().get("collected", {}).get("tareas") or []
        if tareas:
            tareas_txt = "\n".join([f"- {t}" for t in tareas[:5]])
            sections.append(f"TAREAS Y RECORDATORIOS PENDIENTES:\n{tareas_txt}")
            instructions.append("Menciona los recordatorios y tareas pendientes del día.")
        else:
            sections.append("TAREAS Y RECORDATORIOS: No tienes tareas pendientes programadas para hoy.")
            instructions.append("Indica brevemente que no hay tareas pendientes para hoy.")
    else:
        instructions.append("NO menciones tareas ni recordatorios; el usuario desactivó esta opción.")

    # 7. Pregunta de profundización
    if routine.get("profundizar", True):
        instructions.append(
            "Al finalizar tu reporte matutino/diario, concluye preguntando amablemente si el usuario desea profundizar en la lectura de algún correo o noticia en detalle."
        )
    else:
        instructions.append("No agregues preguntas de profundización al final.")

    body = "\n\n".join(sections)
    guide = " ".join(instructions)

    return (
        "[INFORME AUTOMÁTICO DE INICIO DE CYRA — LEE ESTOS DATOS RESUELTOS DIRECTAMENTE Y NO EJECUTES HERRAMIENTAS]\n\n"
        f"{body}\n\n"
        "── INSTRUCCIONES DE LOCUCIÓN ──\n"
        f"Presenta este informe de inicio con voz fluida, elegante y profesional. {guide} "
        "Habla en primera persona como CYRA. Sé concisa y no inventes datos fuera de este reporte. "
        "Estas instrucciones se aplican únicamente a este informe inicial. Si el usuario "
        "habla o escribe, prioriza su petición actual y no retomes ni repitas este "
        "informe o la lectura de correos salvo que lo solicite explícitamente."
    )
