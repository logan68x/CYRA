# -*- coding: utf-8 -*-
"""
core/memory_recall.py
=====================
Recuerdo conversacional determinista para CYRA.

PROBLEMA QUE RESUELVE
---------------------
En el Tablón de preguntas (19:53-19:55) CYRA respondió:

    "No hay registro de que hayamos hablado de la lista del supermercado hoy."
    "Como no tengo registros específicos de ese día, parece que mi memoria
     se me tomó el día libre."

Pero SÍ había registros: los mensajes estaban en
`conversations/*.json`. El motivo es que CYRA depende de que el LLM decida
emitir una tool call para consultar la memoria. Con voz (STT) y con
preguntas vagas como "un tema del 16 de octubre", el modelo casi nunca
emite esa llamada, así que CYRA responde "no tengo registro".

SOLUCIÓN
--------
Un buscador determinista que:
  1. Extrae una fecha del texto ("16 de octubre", "ayer", "hoy", "el lunes").
  2. Busca por palabra clave en TODO el historial (tolerante a acentos).
  3. Devuelve los fragmentos relevantes con su fecha y conversación.
  4. Se ejecuta ANTES del LLM, así que siempre funciona.

Ventaja: no depende de que el modelo "se acuerde" de pedir la información.
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

logger = logging.getLogger("CYRA.MemoryRecall")

BASE_DIR = Path(__file__).resolve().parent.parent
CONVERSATIONS_DIR = BASE_DIR / "conversations"

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
}


def _norm(text: str) -> str:
    """Minúsculas, sin acentos, sin signos."""
    t = unicodedata.normalize("NFD", str(text or ""))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t.lower()).strip()


# ─────────────────────────────────────────────────────────────────────────────
# Detección de intención de recuerdo
# ─────────────────────────────────────────────────────────────────────────────

_RECALL_PATTERNS = [
    r"\bque\s+(?:hablamos|conversamos|habl[eé])\b",
    r"\bde\s+(?:que|lo)\s+(?:hablamos|habl[eé]|conversamos)\b",
    r"\btema\s+(?:de|del)\b",
    r"\bun\s+tema\b",
    r"\bque\s+(?:me\s+)?(?:dijiste|prometiste|agendaste|anotaste)\b",
    r"\b(?:me\s+)?mostr(?:a|ame|ar)\s+(?:la\s+|el\s+|las\s+|los\s+)?",
    r"\b(?:me\s+)?ense(?:n|ñ)(?:a|ame|ar)\s+(?:la\s+|el\s+|las\s+|los\s+)?",
    r"\ble(?:e|eme|er)\s+(?:la\s+|el\s+|las\s+|los\s+)?",
    r"\brevis(?:a|ame|ar)\s+(?:lo\s+)?(?:que|hemos|hablamos)\b",
    r"\brecord(?:a|ame|ar)\b",
    r"\bque\s+era\s+(?:eso|aquello|lo)\b",
    r"\bhoy\s+hablemos\b",
    r"\bque\s+(?:qued[oó]|hab[ií])\s+(?:pendiente|pendientes)\b",
    r"\bya\s+(?:lo|hab[ií])\s+(?:agendado|guardado|anotado|empieza[do])\b",
    r"\bhay\s+registro\b",
    r"\bno\s+hay\s+registro\b",
]

_RECALL_RE = re.compile("|".join(_RECALL_PATTERNS), re.IGNORECASE)


def is_recall_request(text: str) -> bool:
    """True si el usuario está pidiendo que CYRA recuerde algo."""
    return bool(_RECALL_RE.search(text or ""))


# ─────────────────────────────────────────────────────────────────────────────
# Extracción de fecha
# ─────────────────────────────────────────────────────────────────────────────

def extract_date(text: str, today: Optional[datetime] = None) -> Optional[str]:
    """
    Extrae una fecha (YYYY-MM-DD) desde texto en español.
    Soporta: "16 de octubre", "16/10", "ayer", "hoy", "anteayer",
             "el lunes", "el 16", "16 de octubre de 2026".
    Devuelve None si no detecta fecha explícita.
    """
    now = today or datetime.now()
    t = _norm(text)

    # hoy / ayer / anteayer
    if re.search(r"\bhoy\b", t):
        return now.strftime("%Y-%m-%d")
    if re.search(r"\banteayer\b", t):
        return (now - timedelta(days=2)).strftime("%Y-%m-%d")
    if re.search(r"\bayer\b", t):
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")

    # "16 de octubre" (+ año opcional)
    m = re.search(
        r"\b(\d{1,2})\s+de\s+(" + "|".join(MESES.keys()) + r")(?:\s+de\s+(\d{4}))?\b",
        t,
    )
    if m:
        day = int(m.group(1))
        month = MESES[m.group(2)]
        year = int(m.group(3)) if m.group(3) else now.year
        try:
            return datetime(year, month, day).strftime("%Y-%m-%d")
        except ValueError:
            return None

    # "16/10/2026" o "16/10"
    m = re.search(r"\b(\d{1,2})[/](\d{1,2})(?:[/](\d{2,4}))?\b", t)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else now.year
        if year < 100:
            year += 2000
        try:
            return datetime(year, month, day).strftime("%Y-%m-%d")
        except ValueError:
            return None

    # "el lunes" / "el martes"...
    dias = {
        "lunes": 0, "martes": 1, "miercoles": 2, "miércoles": 2, "jueves": 3,
        "viernes": 4, "sabado": 5, "sábado": 5, "domingo": 6,
    }
    m = re.search(r"\b(?:el\s+|el\s+pasado\s+)?(" + "|".join(dias.keys()) + r")\b", t)
    if m:
        target = dias[m.group(1)]
        today_dow = now.weekday()
        delta = (today_dow - target) % 7
        return (now - timedelta(days=delta)).strftime("%Y-%m-%d")

    return None


# ─────────────────────────────────────────────────────────────────────────────
# Extracción de palabra clave de búsqueda
# ─────────────────────────────────────────────────────────────────────────────

_STOPWORDS = {
    "quiero", "que", "como", "para", "con", "una", "uno", "unos", "unas",
    "del", "los", "las", "este", "esta", "esto", "ese", "esa", "hay",
    "puedes", "puede", "mostrame", "muestrame", "leeme", "leer", "buscar",
    "buscame", "dime", "decime", "el", "la", "de", "y", "a", "en", "un",
    "es", "era", "son", "fue", "hemos", "hablemos", "tenemos", "tengo",
    "sobre", "cosa", "temas", "tema", "dia", "dias", "hoy", "ayer", "otro",
    "momento", "favor", "porfa", "gracias", "señor", "senor", "jefe",
    "saira", "cyra", "listo", "nada", "algo", "nuevo", "otra", "otro",
}


def extract_keywords(text: str, max_words: int = 6) -> list[str]:
    """Extrae palabras clave significativas para buscar en el historial."""
    t = _norm(text)
    t = re.sub(
        r"\b" + "|".join([
            "quiero", "quisiera", "necesito", "mostrame", "muestrame", "buscame",
            "buscar", "decime", "dime", "leeme", "enser", "enseniar", "revisa",
            "revise", "recorda", "recuerda", "pasame", "pasame", "traeme",
        ]) + r"\b",
        " ",
        t,
    )
    words = [w for w in re.findall(r"\b\w{3,}\b", t) if w not in _STOPWORDS]
    # quitar meses y días (ya se usan para filtrar por fecha)
    words = [w for w in words if w not in MESES and w not in {
        "lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo",
    }]
    return words[:max_words]


# ─────────────────────────────────────────────────────────────────────────────
# Búsqueda
# ─────────────────────────────────────────────────────────────────────────────

_CONVERSATION_CACHE: dict[str, tuple[int, list[dict]]] = {}


def _load_conv_messages_cached(path: Path) -> list[dict]:
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return []
    key = str(path)
    cached = _CONVERSATION_CACHE.get(key)
    if cached is not None and cached[0] == mtime_ns:
        return cached[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    conv_id = data.get("id", path.stem)
    conv_title = data.get("title", "")
    rows: list[dict] = []
    for m in data.get("messages", []):
        ts = m.get("timestamp", "")
        try:
            day = datetime.fromisoformat(ts).strftime("%Y-%m-%d")
        except Exception:
            day = ""
        rows.append({
            "conv": conv_id,
            "conv_title": conv_title,
            "role": m.get("role", ""),
            "content": str(m.get("content", "")),
            "timestamp": ts,
            "day": day,
        })
    _CONVERSATION_CACHE[key] = (mtime_ns, rows)
    return rows


def _iter_messages():
    """Itera todos los mensajes de todas las conversaciones (con caché por mtime)."""
    if not CONVERSATIONS_DIR.exists():
        return
    for f in CONVERSATIONS_DIR.glob("*.json"):
        yield from _load_conv_messages_cached(f)


def search_history(
    keywords: list[str],
    day: Optional[str] = None,
    limit: int = 12,
    prefer_user: bool = True,
) -> list[dict]:
    """
    Busca mensajes que contengan alguna de las palabras clave.
    Si `day` se pasa, filtra solo ese día.

    `prefer_user=True` ordena primero los mensajes del USUARIO, porque
    cuando alguien pregunta "¿qué agregué a la lista?" lo relevante es lo
    que ÉL dijo, no la respuesta de CYRA.
    """
    if not keywords and not day:
        return []

    kws = [_norm(k) for k in keywords if k]
    hits = []
    for msg in _iter_messages():
        if day and msg["day"] != day:
            continue
        if not kws:
            hits.append(msg)
            continue
        content = _norm(msg["content"])
        matched = [k for k in kws if k in content]
        if matched:
            msg = dict(msg)
            msg["matched"] = matched
            hits.append(msg)

    # Orden: primero los del usuario, luego por fecha descendente.
    if prefer_user:
        hits.sort(key=lambda m: (
            0 if m.get("role") == "user" else 1,
            # invertimos el timestamp para que el más nuevo quede primero
            _invert_key(m.get("timestamp", "")),
        ))
    else:
        hits.sort(key=lambda m: m.get("timestamp", ""), reverse=True)
    return hits[:limit]


def _invert_key(ts: str) -> str:
    """Clave de ordenamiento inverso para timestamps ISO (más nuevo primero)."""
    return "".join(chr(0x10FFFF - ord(c)) if ord(c) < 0x10FFFF else c for c in ts)


def recall(text: str) -> dict:
    """
    API principal: interpreta la pregunta y devuelve los recuerdos relevantes.

    Devuelve:
        {
            "asked": bool,          # ¿el texto era una petición de recuerdo?
            "day": "YYYY-MM-DD"|None,
            "keywords": [...],
            "matches": [...],
            "total": int,
        }
    """
    asked = is_recall_request(text)
    day = extract_date(text)
    keywords = extract_keywords(text)

    matches = search_history(keywords, day=day) if (keywords or day) else []

    # Si hubo keywords pero 0 resultados, reintentar sin filtro de fecha
    # (puede haberse equivocado de día).
    if not matches and keywords and day:
        matches = search_history(keywords, day=None)

    return {
        "asked": asked,
        "day": day,
        "keywords": keywords,
        "matches": matches,
        "total": len(matches),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Formateo para el LLM / para el usuario
# ─────────────────────────────────────────────────────────────────────────────

def format_recall(result: dict, max_chars: int = 2200) -> str:
    """Convierte el resultado de `recall` en texto inyectable en el prompt."""
    if not result.get("matches"):
        day = result.get("day")
        when = f" del {day}" if day else ""
        return (
            f"[MEMORIA CYRA] Busqué en el historial{when} con las palabras "
            f"{result.get('keywords') or '(sin keywords)'} y NO encontré "
            f"coincidencias. Decí con honestidad que no hay registro, "
            f"sin inventar."
        )

    lines = ["[MEMORIA CYRA — fragmentos relevantes recuperados del historial]"]
    for m in result["matches"]:
        who = {"user": "Usuario", "assistant": "CYRA"}.get(m["role"], m["role"])
        content = m["content"][:400].replace("\n", " ")
        lines.append(
            f"- [{m.get('day')}] {who}: {content}"
        )
    return "\n".join(lines)[:max_chars]


def format_user_reply(result: dict) -> str:
    """Respuesta directa al usuario cuando sí encontró los recuerdos."""
    if not result.get("matches"):
        return ""
    m = result["matches"][0]
    others = len(result["matches"]) - 1
    extra = f" (y {others} fragmento{'s' if others > 1 else ''} más)" if others else ""
    content = m["content"][:600].replace("\n", " ")
    who = {"user": "Usted dijo", "assistant": "CYRA respondió"}.get(m["role"], m["role"])
    return (
        f"Encontré esto{extra} del {m.get('day')}:\n\n"
        f"**{who}:** {content}\n\n"
        f"¿Es esto lo que buscaba, señor?"
    )


if __name__ == "__main__":
    import sys
    q = " ".join(sys.argv[1:]) or "Quiero que me muestres la lista de supermercado."
    r = recall(q)
    print(json.dumps({k: v for k, v in r.items() if k != "matches"}, ensure_ascii=False, indent=2))
    print()
    print(format_recall(r))
    if r["matches"]:
        print()
        print("---- REPLY ----")
        print(format_user_reply(r))