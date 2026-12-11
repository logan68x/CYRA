# -*- coding: utf-8 -*-
"""core/language.py — Detección ligera de idioma (español / portugués) para CYRA.

CYRA responde en portugués de Brasil cuando:
  1. el texto que escribe el usuario es portugués, o
  2. el teléfono es de Brasil (código de país +55).

No requiere dependencias externas: usa heurísticas léxicas con tokens y una
comprobación del código de país sobre los dígitos del teléfono.
"""
from __future__ import annotations

import re
import unicodedata


def strip_accents(text: str) -> str:
    """Elimina tildes/acentos (é -> e) para comparar de forma robusta."""
    d = unicodedata.normalize("NFD", str(text or ""))
    return "".join(c for c in d if unicodedata.category(c) != "Mn")


def only_digits(value) -> str:
    return re.sub(r"[^0-9]", "", str(value or ""))


def is_brazil_phone(phone) -> bool:
    """True si el número (o chatId de WhatsApp) corresponde a Brasil (+55).

    En WhatsApp los números vienen con código de país: Argentina '549...', Brasil
    '5511...', etc. Solo Brasil empieza con '55' (Argentina usa '54', Chile '56').
    """
    digits = only_digits(phone)
    if not digits:
        return False
    return digits.startswith("55")


_PT_PHRASES = (
    "bom dia", "boa tarde", "boa noite", "tudo bem", "tudo bom",
    "a gente", "e ai", "eai", "segunda-feira", "terca-feira",
    "quarta-feira", "quinta-feira", "sexta-feira",
)

_PT_WORDS = {
    "voce", "vc", "vcs", "voces", "galera", "pessoal", "turma",
    "obrigado", "obrigada", "obg", "vlw", "valeu", "tchau", "blz", "beleza",
    "nao", "sim", "tudo", "ne", "kkk", "kkkk", "rsrs", "rsrsrs",
    "estou", "tou", "foi", "fazer", "falar", "quero", "posso", "querem",
    "vou", "muito", "tambem", "entao", "hoje", "amanha", "agora",
    "comigo", "pra", "meu", "minha", "nosso", "nossa", "dele", "dela",
    "mensagem", "terca", "quarta",
}

_ES_WORDS = {
    "hola", "gracias", "vos", "tu", "vosotros", "teneis", "hoy", "manana",
    "con", "sin", "para", "como", "estas", "estoy", "quiero", "puedo",
    "necesito", "buenos", "buenas",
}

_WORD_RE = re.compile(r"[a-z0-9]+")


def looks_portuguese(text: str) -> bool:
    """Heurística: True si el texto contiene marcadores fuertes de portugués."""
    if not text or not str(text).strip():
        return False
    normalized = strip_accents(str(text)).lower()
    padded = " " + normalized + " "
    phrase_hits = sum(1 for p in _PT_PHRASES if (" " + p + " ") in padded)
    words = set(_WORD_RE.findall(normalized))
    word_hits = len(words & _PT_WORDS)
    pt_hits = phrase_hits + word_hits
    if pt_hits == 0:
        return False
    es_hits = len(words & _ES_WORDS)
    return pt_hits >= es_hits


def detect_language(text: str = "", phone: str = "") -> str:
    """Devuelve 'pt' (portugués de Brasil) o 'es' (español).

    Prioridad:
      1. Teléfono de Brasil (+55) → 'pt'.
      2. Texto con marcadores portugueses → 'pt'.
      3. Por defecto → 'es'.
    """
    if is_brazil_phone(phone):
        return "pt"
    if looks_portuguese(text):
        return "pt"
    return "es"


def language_name(lang: str) -> str:
    """Nombre humano del idioma para incluir en prompts."""
    return "portugués de Brasil" if str(lang or "").lower() == "pt" else "español rioplatense"


def language_instruction(lang: str) -> str:
    """Instrucción de idioma lista para insertar en un prompt de generación."""
    if str(lang or "").lower() == "pt":
        return (
            "Respondé en portugués de Brasil natural y correcto. "
            "Usá o tratamento 'você' e formas brasileiras; nunca uses espanhol nem 'vosotros'."
        )
    return (
        "Respondé en español rioplatense natural. "
        "Usá voseo cuando corresponda y nunca formas de vosotros como 'tenéis'."
    )
