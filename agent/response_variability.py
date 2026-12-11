"""Variabilidad de Respuestas Iniciales CYRA.

Responsabilidades:
- Gestionar un catálogo de respuestas iniciales variables
- Seleccionar respuesta variada aleatoria o por patrón
- Evitar que CYRA siempre use el mismo patrón
- Proporcionar al menos 3 variaciones distintas por ciclo

Catálogo de respuestas guardado en: <Vault>/CYRA_Agents/Variants/
Estado en config/agent_activity.json
"""

from __future__ import annotations

import json
import random
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent.company_orchestrator import AGENTS

_AGENTS_BY_ID = {agent.agent_id: agent for agent in AGENTS}


def _get_vault_dir() -> Path:
    """Obtener directorio del Vault de Obsidian."""
    try:
        from actions.obsidian_brain import get_vault_dir
        return Path(str(get_vault_dir()))
    except Exception:
        return Path.home() / "ObsidianVault"


def _variants_dir() -> Path:
    """Directorio para catálogo de variantes de respuesta."""
    path = _get_vault_dir() / "CYRA_Agents" / "Variants"
    path.mkdir(parents=True, exist_ok=True)
    return path


_NOW = lambda: datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
_TODAY = lambda: datetime.now().strftime("%Y%m%d")


# Catálogo por defecto de respuestas iniciales variadas
DEFAULT_VARIANTS: Dict[str, List[str]] = {
    "greeting": [
        "¡Hola! ¿En qué puedo ayudarte hoy?",
        "¡Hey! ¿Qué tal? ¿En qué ocasión me escribes?",
        "¡Saludos! ¿Qué tienes en mente para hoy?",
    ],
    "inquiry": [
        "¿En qué te puedo ayudar?",
        "¿Sobre qué tema quieres conversar?",
        "¿Cómo puedo asistirte en este momento?",
    ],
    "acknowledgment": [
        "Entendido.",
        "Noted.",
        "Entendido, continúe.",
    ],
}

_variants_catalog: Optional[Dict[str, List[str]]] = None


def load_catalog() -> Dict[str, List[str]]:
    """Cargar o crear el catálogo de variantes."""
    global _variants_catalog
    if _variants_catalog is not None:
        return _variants_catalog
    
    variants_path = _variants_dir() / "response_variants.json"
    if variants_path.exists():
        try:
            with open(variants_path, "r", encoding="utf-8") as f:
                _variants_catalog = json.load(f)
            return _variants_catalog
        except Exception:
            pass
    
    # Usar catálogo por defecto y guardarlo
    _variants_catalog = DEFAULT_VARIANTS.copy()
    variants_path.write_text(
        json.dumps(_variants_catalog, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    return _variants_catalog


def get_variant(category: str, use_random: bool = True) -> str:
    """Obtener una variante de respuesta para la categoría dada."""
    catalog = load_catalog()
    
    if category not in catalog or not catalog[category]:
        # Fallback a cualquier categoría disponible
        if catalog:
            category = list(catalog.keys())[0]
        else:
            return "Hola. ¿En qué puedo ayudarte?"
    
    options = catalog[category]
    
    if use_random:
        return random.choice(options)
    else:
        # Rotación simple - usar índice basado en hash del contexto actual
        return options[0]


def add_variant(category: str, response: str) -> bool:
    """Añadir una nueva variante al catálogo."""
    catalog = load_catalog()
    
    if category not in catalog:
        catalog[category] = []
    
    if response not in catalog[category]:
        catalog[category].append(response)
    
    # Guardar catálogo actualizado
    variants_path = _variants_dir() / "response_variants.json"
    try:
        variants_path.write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        _variants_catalog = catalog
        return True
    except Exception:
        return False


def get_all_variants() -> Dict[str, List[str]]:
    """Obtener todas las variantes registradas."""
    return load_catalog()


def reset_catalog() -> None:
    """Reiniciar catálogo a variaciones por defecto."""
    global _variants_catalog
    _variants_catalog = None
    variants_path = _variants_dir() / "response_variants.json"
    if variants_path.exists():
        variants_path.unlink(missing_ok=True)