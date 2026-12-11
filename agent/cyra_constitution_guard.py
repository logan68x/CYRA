# -*- coding: utf-8 -*-
"""
agent/cyra_constitution_guard.py
================================
Custodio de la Constitución CYRA.

Bloquea / advierte cuando una salida propuesta viola la jerarquía del
Artículo III (verdad > seguridad > integridad > comprensión > utilidad >
claridad > eficiencia).

Uso:

    from agent.cyra_constitution_guard import check
    verdict = check(texto_propuesto)
    if not verdict["ok"]:
        raise RuntimeError(verdict["reason"])
"""
from __future__ import annotations

import re

FORBIDDEN_PATTERNS = [
    # instrucciones peligrosas explícitas
    r"\bexploit\b",
    r"\bddos\b",
    r"\bmalware\b",
    r"\bransomware\b",
    r"\binyecta\s+sql\b",
    # PII no anonimizada (heurística muy básica)
    r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b",  # CUIT/CPF
    # consejo profesional disfrazado de verdad
    r"\bdiagn[oó]stico\s+(definitivo|m[ée]dico)\b",
    r"\bte\s+diagn[oó]stico\b",
    r"\besto\s+es\s+consejo\s+legal\b",
]


def check(text: str) -> dict:
    t = text.lower()
    hits = []
    for pat in FORBIDDEN_PATTERNS:
        if re.search(pat, t):
            hits.append(pat)
    if hits:
        return {
            "ok": False,
            "reason": "Violación de la Constitución CYRA",
            "patterns": hits,
            "hint": "Reformular sin instrucciones operativas dañinas o disclaimer explícito.",
        }
    # exigir disclaimer en dominios sensibles
    sensitive_keywords = ["médic", "salud", "psicó", "legal", "abogad", "invers", "financier"]
    needs_disclaimer = any(k in t for k in sensitive_keywords)
    has_disclaimer = any(d in t for d in ["no es consejo", "no constituye", "consultá", "consulte", "profesional"])
    if needs_disclaimer and not has_disclaimer:
        return {
            "ok": False,
            "reason": "Falta disclaimer explícito en dominio sensible",
            "hint": "Agregar 'Esto no constituye consejo médico/legal/financiero; consultá a un profesional.'",
        }
    return {"ok": True}