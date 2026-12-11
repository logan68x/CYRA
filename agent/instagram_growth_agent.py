"""Agente editorial de Instagram: estrategia, redacción y colaboración con Hermes."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any


def _extract_json(text: str) -> dict[str, Any]:
    match = re.search(r"\{[\s\S]*\}", text or "")
    if not match:
        return {}
    try:
        return json.loads(match.group(0))
    except Exception:
        return {}


def build_campaign(parameters: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    count = max(1, min(int(parameters.get("count", 3) or 3), 7))
    media_url = str(parameters.get("media_url") or parameters.get("image_url") or "").strip()
    if not media_url.startswith("https://"):
        return {"ok": False, "error": "Indique una URL HTTPS pública para la imagen o video de la campaña.", "posts": []}
    brief = str(parameters.get("brief") or parameters.get("content") or parameters.get("text") or "Presentar capacidades útiles y reales de CYRA").strip()
    context = {
        "goal": config.get("goal"), "audience": config.get("audience"),
        "brand_voice": config.get("brand_voice"), "topics": config.get("topics"),
        "brief": brief, "posts": count,
    }
    hermes_used, hermes_advice = False, ""
    if config.get("use_hermes", True):
        try:
            from actions.hermes_connector import hermes_query
            answer = hermes_query("Analiza este brief de Instagram y propone ángulos, diferenciación y riesgos reputacionales. Devuelve recomendaciones breves.", context, "all")
            if answer and "no está" not in answer.lower() and "error" not in answer.lower():
                hermes_used, hermes_advice = True, answer[:4000]
        except Exception:
            pass
    prompt = f"""Actúa como agente editorial de CYRA. Crea {count} publicaciones de Instagram en español.
Objetivo: {context['goal']}
Audiencia: {context['audience']}
Voz: {context['brand_voice']}
Pilares: {context['topics']}
Brief: {brief}
Consejo de Hermes: {hermes_advice or 'No disponible'}
No inventes logros, clientes ni métricas. Evita spam y promesas engañosas. Cada caption debe incluir una apertura clara, valor concreto, llamada a la conversación y máximo 5 hashtags relevantes.
Devuelve SOLO JSON válido: {{"strategy":"resumen","posts":[{{"caption":"...","pillar":"..."}}]}}"""
    payload = {}
    try:
        from core.ai_router import route_request
        payload = _extract_json(route_request(prompt))
    except Exception:
        payload = {}
    posts = payload.get("posts") if isinstance(payload.get("posts"), list) else []
    if not posts:
        pillars = [p.strip() for p in str(config.get("topics", "CYRA")).split(",") if p.strip()] or ["CYRA"]
        posts = [{"caption": f"{brief}\n\n¿Qué tarea te gustaría delegarle a CYRA?\n\n#CYRA #InteligenciaArtificial #Productividad", "pillar": pillars[i % len(pillars)]} for i in range(count)]
    start = datetime.now(timezone.utc) + timedelta(hours=24)
    normalized = []
    for index, post in enumerate(posts[:count]):
        normalized.append({
            "caption": str(post.get("caption", "")).strip(),
            "pillar": str(post.get("pillar", "CYRA")).strip(),
            "media_url": media_url,
            "media_type": str(parameters.get("media_type", "IMAGE")).upper(),
            "scheduled_at": (start + timedelta(days=index * 2)).isoformat(timespec="seconds"),
        })
    return {"ok": True, "strategy": payload.get("strategy", "Campaña de valor y conversación"), "posts": normalized, "hermes_used": hermes_used}
