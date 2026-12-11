# -*- coding: utf-8 -*-
"""
core/mode_guard.py
==================
Control de modo conversacional para CYRA.

PROBLEMA QUE RESUELVE
---------------------
Cuando el usuario dice "salir del modo coach", "activar CYRA", "salir del
modo psicóloga", CYRA se queda atrapada en ese modo. La causa es que la
skill activa vive en `config/active_skill.json` y se inyecta en CADA prompt
para siempre. El único camino para desactivarla era que el LLM emitiera una
tool call `switch_skill`, algo que no ocurre de forma fiable (especialmente
con voz/STT, donde el modelo a veces no decide emitir la llamada).

SOLUCIÓN
--------
Un detector determinista (regex + normalización de texto) que se ejecuta
ANTES del LLM. Si detecta una orden de salida/activación, desactiva la skill
y devuelve un mensaje de confirmación. No depende del LLM, así que siempre
funciona.

Ventaja adicional: funciona también con errores de STT ("salir del modo
coach", "salir del modo code", "activasar cyra").
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger("CYRA.ModeGuard")

BASE_DIR = Path(__file__).resolve().parent.parent
ACTIVE_SKILL_FILE = BASE_DIR / "config" / "active_skill.json"


# ─────────────────────────────────────────────────────────────────────────────
# Normalización (tolerante a errores de STT y acentos)
# ─────────────────────────────────────────────────────────────────────────────

def _normalize(text: str) -> str:
    """Minúsculas, sin acentos, sin signos, espacios colapsados."""
    t = unicodedata.normalize("NFD", str(text or ""))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = t.lower()
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


# Palabras que, aunque el STT las arruine, el usuario claramente quiso decir.
_STT_TOLERANCE = {
    "code": "coach",
    "coc": "coach",
    "cocsh": "coach",
    "cotch": "coach",
    "coch": "coach",
    "psicologa": "psicologo",
    "sicologa": "psicologo",
    "sicologo": "psicologo",
    "activate": "activa",
    "activar": "activa",
}

# Errores de STT reportados en el Tablón (19:55) que NO son órdenes de modo
# y que antes disparaban el modo cook por el alias "cook".
_STT_HOMOPHONES = {
    "cook": "coc",       # "salir del modo cook" -> "coc" -> "coach"
    "gock": "coc",
    "cau": "coach",
}


def _apply_stt_tolerance(t: str) -> str:
    for bad, good in _STT_HOMOPHONES.items():
        t = re.sub(rf"\b{bad}\b", good, t)
    for bad, good in _STT_TOLERANCE.items():
        t = re.sub(rf"\b{bad}\b", good, t)
    return t


# ─────────────────────────────────────────────────────────────────────────────
# Patrones de orden de SALIR / DESACTIVAR
# ─────────────────────────────────────────────────────────────────────────────

_EXIT_PATTERNS = [
    # "salir del modo coach", "salí del modo psicología"
    r"\bsalir\s+del?\s+modo\b",
    r"\bsali\s+del?\s+modo\b",
    r"\bsalir\s+de\s+(?:la\s+)?(?:skill|modo|especialidad|perfil)\b",
    r"\bsalir\s+(?:del\s+)?(?:coach|psicologo|entrenador|terapeuta)\b",
    # "salir coach", "deja de ser coach"
    r"\bdeja\s+de\s+(?:ser|hablar|actuar)\b",
    r"\bdejá\s+de\s+(?:ser|hablar|actuar)\b",
    # "activar CYRA", "activa CYRA", "vuelve a ser CYRA", "modo CYRA"
    r"\bactiva(?:r)?\s+(?:a\s+)?cyra\b",
    r"\bvolv(?:e|é|amos|er|ió|iste|as|an)\s+a\s+(?:ser\s+)?cyra\b",
    r"\bmodo\s+(?:cyra|general|normal|neutral|default)\b",
    r"\breestable(?:cer|ece|ezco)\s+(?:el\s+)?modo\b",
    r"\bquita(?:r)?\s+(?:el\s+)?modo\b",
    r"\bdesactiva(?:r)?\s+(?:el\s+)?(?:modo|skill|coach|psicologo)\b",
    r"\bvolver\s+al?\s+modo\s+(?:general|normal|cyra|neutral)\b",
    r"\bnormaliza(?:r)?\s+(?:el\s+)?modo\b",
    # "ya no quiero coach"
    r"\bya\s+no\s+(?:quiero|seas|actues\s+como)\b",
    r"\bno\s+quiero\s+(?:que\s+)?(?:seas|actues|hables)\s+como\b",
    r"\btermina(?:r)?\s+(?:el\s+)?modo\b",
    r"\bcerra(?:r)?\s+(?:el\s+)?modo\b",
]

# Orden explícita de ACTIVAR una skill concreta (no es salida).
# IMPORTANTE: el verbo de acción es obligatorio. La palabra "modo" por sí sola
# NO activa la skill, porque "salir del modo coach" contiene "modo coach" y
# matchearía aquí, tapando la detección de salida.
_ACTIVATE_SKILL_HINT = re.compile(
    r"\b(?:activar|activa|activemos|activen|activalo|cambiame|cambiar|cambio)\s+"
    r"(?:al\s+|a\s+|el\s+)?(?:modo\s+|skill\s+)?"
    r"(coach|code|psicolog|entrenador|terapeuta|ciber|seguridad|seo|"
    r"community|instagram|ventas|pedidos|soporte)\b"
)


def _matches_exit(text_norm: str) -> Optional[str]:
    """
    Devuelve el nombre de la skill a la que se refiere la orden de salida,
    o None si no es una orden de salida.
    """
    # Si es una orden de ACTIVAR una skill concreta, no es salida.
    if _ACTIVATE_SKILL_HINT.search(text_norm):
        return None

    for pat in _EXIT_PATTERNS:
        if re.search(pat, text_norm):
            # Extraer la skill mencionada, si la hay.
            m = re.search(
                r"\b(?:modo\s+)?(coach|coc|code|psicologo|psicologa|entrenador|"
                r"terapeuta|ciber|seguridad|seo|community|instagram|ventas|"
                r"pedidos|soporte)\b",
                text_norm,
            )
            return m.group(1) if m else "*"  # "*" = cualquier skill
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Mapeo de alias → skill id
# ─────────────────────────────────────────────────────────────────────────────

_SKILL_ALIAS_MAP = {
    "coach": "coach_deportiva",
    "code": "coach_deportiva",
    "psicologo": "coach_deportiva",
    "psicologa": "coach_deportiva",
    "entrenador": "coach_deportiva",
    "terapeuta": "coach_deportiva",
    "ciber": "ciberseguridad",
    "seguridad": "ciberseguridad",
    "seo": "seo",
    "community": "community_manager",
    "redes": "community_manager",
    "instagram": "instagram_growth",
    "ventas": "asistente_ventas",
    "pedidos": "asistente_pedidos",
    "soporte": "soporte_tecnico",
}


# ─────────────────────────────────────────────────────────────────────────────
# Estado
# ─────────────────────────────────────────────────────────────────────────────

def get_active_skill() -> Optional[str]:
    if not ACTIVE_SKILL_FILE.exists():
        return None
    try:
        data = json.loads(ACTIVE_SKILL_FILE.read_text(encoding="utf-8"))
        return data.get("active_skill")
    except Exception:
        return None


def get_active_skill_name() -> Optional[str]:
    if not ACTIVE_SKILL_FILE.exists():
        return None
    try:
        data = json.loads(ACTIVE_SKILL_FILE.read_text(encoding="utf-8"))
        return data.get("name")
    except Exception:
        return None


def deactivate_skill(skill_id: Optional[str] = None) -> Tuple[bool, str]:
    """
    Desactiva la skill activa (o una skill específica).
    Devuelve (éxito, mensaje).
    """
    from core.skills_manager import set_active_skill

    current = get_active_skill()
    target = skill_id
    if target and target != "*":
        target = _SKILL_ALIAS_MAP.get(target, target)
        # Si(Request de salida menciona una skill que no está activa,
        # igualmente restablecemos el modo general: el usuario quiere salir.
        if current and target != current:
            pass  # igual limpiamos, porque la intención es salir del modo
    # Si no hay skill activa, igual confirmamos que estamos en modo general.
    result = set_active_skill(None)
    logger.info(f"[ModeGuard] Skill desactivada (antes: {current})")
    return True, result


# ─────────────────────────────────────────────────────────────────────────────
# API principal
# ─────────────────────────────────────────────────────────────────────────────

def detect_exit_command(text: str) -> Optional[str]:
    """
    Devuelve el nombre de skill si `text` es una orden de salir/cambiar modo.
    Devuelve None si no lo es.
    """
    t = _normalize(text)
    if not t:
        return None
    t = _apply_stt_tolerance(t)
    return _matches_exit(t)


def handle_message(text: str) -> Optional[dict]:
    """
    Punto de entrada para el loop de mensajes de CYRA.

    Devuelve None si el mensaje NO es una orden de modo (hay que seguir el
    flujo normal hacia el LLM).

    Devuelve un dict {"handled": True, "result": "...", "skill": ...} si el
    mensaje era una orden de modo y ya fue procesado.
    """
    skill_ref = detect_exit_command(text)
    if skill_ref is None:
        return None

    active = get_active_skill()
    active_name = get_active_skill_name()
    ok, result = deactivate_skill(skill_ref)

    # Mensaje de confirmación en la personalidad de CYRA (británico seco).
    if active:
        msg = (
            f"Modo restablecido, señor. Dejé de ser "
            f"«{active_name or active}» y vuelvo a ser CYRA. "
            f"¿En qué le ayudo?"
        )
    else:
        msg = (
            f"Ya estoy en modo general CYRA, señor. "
            f"¿Qué necesita?"
        )

    return {
        "handled": True,
        "result": msg,
        "skill_before": active,
        "skill_requested": skill_ref,
        "raw": result,
    }


def force_general_mode() -> Tuple[bool, str]:
    """Fuerza el modo general (utilizable al iniciar la app)."""
    return deactivate_skill("*")