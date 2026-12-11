"""
CYRA Feature Announcer — core/feature_announcer.py
============================================================
Sistema de anuncio de nuevas capacidades al inicio de CYRA.

Flujo:
  1. Al arrancar, lee config/new_features.json
  2. Si hay entradas en "pending", construye un mensaje de anuncio
  3. CYRA lo inyecta en la sesión como [SISTEMA] para que lo lea en voz alta
  4. Las features anunciadas se mueven de "pending" → "announced"
  5. No se vuelven a anunciar en futuros arranques

Cómo agregar nuevas features:
  Edita config/new_features.json y agrega una entrada a "pending":
  {
    "id":          "nombre_unico",
    "version":     "1.x.x",
    "date":        "YYYY-MM-DD",
    "title":       "Nombre legible de la feature",
    "description": "Descripción corta de qué puede hacer CYRA ahora",
    "tools":       ["tool_name_1", "tool_name_2"],
    "demo_prompt": "(Opcional) Sugerencia de cómo probarlo"
  }
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_LOCK = threading.Lock()


def _get_features_path() -> Path:
    here = Path(__file__).resolve().parent.parent
    return here / "config" / "new_features.json"


def _load_features() -> Dict[str, Any]:
    path = _get_features_path()
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"pending": [], "announced": []}


def _save_features(data: Dict[str, Any]) -> None:
    path = _get_features_path()
    tmp = path.with_suffix(".tmp")
    # Preservar comentarios-clave del archivo original
    clean = {k: v for k, v in data.items() if not k.startswith("_comment")}
    # Restaurar comentarios para mantener el archivo legible
    output = {
        "_comment":  "Este archivo controla los anuncios de nuevas capacidades de CYRA al inicio.",
        "_comment2": "Agrega entradas en 'pending' al implementar nuevas features.",
        **clean,
    }
    tmp.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def get_pending_features() -> List[Dict[str, Any]]:
    """Retorna la lista de features pendientes de anunciar."""
    data = _load_features()
    return data.get("pending") or []


def mark_features_announced(feature_ids: List[str]) -> None:
    """Mueve las features con los IDs dados de 'pending' → 'announced'."""
    if not feature_ids:
        return
    with _LOCK:
        data = _load_features()
        pending = data.get("pending") or []
        announced = data.get("announced") or []

        still_pending = []
        for feat in pending:
            if feat.get("id") in feature_ids:
                feat["announced_at"] = datetime.now(timezone.utc).isoformat()
                announced.append(feat)
            else:
                still_pending.append(feat)

        data["pending"] = still_pending
        data["announced"] = announced
        _save_features(data)


def build_announcement_message(features: List[Dict[str, Any]]) -> Optional[str]:
    """
    Construye el mensaje de anuncio que CYRA leerá en voz alta al arrancar.
    Retorna None si no hay nada que anunciar.
    """
    if not features:
        return None

    if len(features) == 1:
        feat = features[0]
        title = feat.get("title", "nueva capacidad")
        desc  = feat.get("description", "")
        demo  = feat.get("demo_prompt", "")

        msg = (
            f"[ANUNCIO DE NUEVA CAPACIDAD — léelo en voz alta, con entusiasmo controlado]\n"
            f"Señor, desde esta versión cuento con una nueva herramienta: {title}. "
            f"{desc} "
            f"¿Le gustaría probarlo ahora?"
        )
        if demo:
            msg += f"\nSugerencia: {demo}"
    else:
        titles = ", ".join(f.get("title", "feature") for f in features[:-1])
        last   = features[-1].get("title", "feature")
        titles_str = f"{titles} y {last}"

        descs = " ".join(
            f.get("description", "") for f in features
        )

        msg = (
            f"[ANUNCIO DE NUEVAS CAPACIDADES — léelo en voz alta, con entusiasmo controlado]\n"
            f"Señor, tengo {len(features)} nuevas herramientas disponibles desde este arranque: "
            f"{titles_str}. "
            f"{descs} "
            f"¿Le gustaría que le mostrara alguna de ellas?"
        )

    return msg


def check_and_get_announcement() -> Optional[str]:
    """
    Punto de entrada principal.
    Retorna el texto de anuncio si hay features pendientes, None si no.
    No marca nada como anunciado todavía — llama a mark_features_announced() después.
    """
    features = get_pending_features()
    return build_announcement_message(features)


def get_pending_ids() -> List[str]:
    """Retorna solo los IDs de features pendientes."""
    return [f.get("id", "") for f in get_pending_features() if f.get("id")]
