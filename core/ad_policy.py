"""Publicidad contextual para Free, calculada localmente sin guardar consultas."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
STATE_PATH = BASE_DIR / "config" / "ad_interests.json"

CATEGORIES = {
    "tecnologia": ("programar", "código", "python", "computadora", "ia", "software", "celular"),
    "productividad": ("tarea", "agenda", "recordatorio", "trabajo", "proyecto", "documento"),
    "musica": ("música", "spotify", "canción", "playlist", "artista"),
    "viajes": ("viaje", "vuelo", "hotel", "turismo", "mapa", "destino"),
    "negocios": ("ventas", "cliente", "factura", "empresa", "stock", "precio"),
}
SLOTS = {
    "tecnologia": {"title": "Tecnología para su flujo", "copy": "Explore herramientas seleccionadas para trabajo digital."},
    "productividad": {"title": "Organice su próxima meta", "copy": "Soluciones para planificar proyectos y equipos."},
    "musica": {"title": "Su espacio de audio", "copy": "Descubra servicios y accesorios para escuchar mejor."},
    "viajes": {"title": "Planifique su próxima ruta", "copy": "Opciones relevantes para viajes y movilidad."},
    "negocios": {"title": "Impulse su operación", "copy": "Servicios para ventas, gestión y crecimiento."},
    "general": {"title": "Espacio patrocinado", "copy": "Recomendación contextual de la edición Gratuita."},
}


def _load() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"counts": {}}


def record_interest(text: str) -> dict:
    normalized = re.sub(r"\s+", " ", str(text or "").lower())[:1000]
    state = _load()
    counts = state.setdefault("counts", {})
    for category, terms in CATEGORIES.items():
        if any(term in normalized for term in terms):
            counts[category] = min(int(counts.get(category, 0)) + 1, 999)
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    # Sólo categorías acumuladas: nunca la consulta ni el texto original.
    STATE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    return slot()


def slot() -> dict:
    counts = _load().get("counts", {})
    category = max(counts, key=counts.get) if counts else "general"
    return {"ok": True, "category": category, **SLOTS.get(category, SLOTS["general"]), "local_only": True}
