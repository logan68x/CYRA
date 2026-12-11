"""Gerente de Diálogo CYRA - Contexto y Memoria de Conversación.

Responsabilidades:
- Mantener contexto de conversación por turno
- Prevenir repeticiones de respuestas
- Almacenar y recuperar historial de diálogo
- Gestionar memoria a corto y largo plazo
- Detectar intenciones y entidades en el contexto

Almacena estado en: <Vault>/CYRA_Agents/Conversaciones/dialogue_manager_<fecha>.md
Estado persistente en config/agent_activity.json
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agent.company_orchestrator import AGENTS

_AGENTS_BY_ID = {agent.agent_id: agent for agent in AGENTS}

_VAULT_DIR_PATTERN = Path("<VAULT>")  # Se resolverá dinámicamente


def _get_vault_dir() -> Path:
    """Obtener directorio del Vault de Obsidian."""
    try:
        from actions.obsidian_brain import get_vault_dir
        return Path(str(get_vault_dir()))
    except Exception:
        # Fallback: buscar directorio común
        return Path.home() / "ObsidianVault"


def _dialogue_dir() -> Path:
    """Directorio para archivos de diálogo/Conversación."""
    path = _get_vault_dir() / "CYRA_Agents" / "Conversaciones"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _activity_file() -> Path:
    """Archivo de estado de actividad."""
    return Path(__file__).resolve().parent.parent / "config" / "agent_activity.json"


_NOW = lambda: datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
_TODAY = lambda: datetime.now().strftime("%Y%m%d")


class DialogueMemory:
    """Clase que gestiona la memoria de conversación."""
    
    def __init__(self, max_turns: int = 50, max_chars: int = 10000):
        self.max_turns = max_turns
        self.max_chars = max_chars
        self.turns: List[Dict[str, str]] = []
        self._hash_cache: set = set()
    
    def add_turn(self, speaker: str, text: str, role: str = "user") -> None:
        """Añadir un turno a la memoria."""
        normalized = text.strip().lower() if text else ""
        text_hash = hash(normalized) if normalized else None
        
        # Evitar duplicados consecutivos inmediatos
        if self.turns and text_hash == self.turns[-1].get("text_hash"):
            return
        
        entry = {
            "speaker": speaker,
            "text": text,
            "role": role,
            "timestamp": _NOW(),
            "text_hash": text_hash,
        }
        
        self.turns.append(entry)
        
        # Mantener límite de turns
        if len(self.turns) > self.max_turns:
            self.turns = self.turns[-self.max_turns:]
        
        # Actualizar hash cache
        self._hash_cache = set()
        for t in self.turns:
            if t.get("text_hash"):
                self._hash_cache.add(t["text_hash"])
    
    def get_context(self, last_n: int = 10) -> str:
        """Obtener contexto de los últimos N turnos."""
        recent = self.turns[-last_n:] if len(self.turns) >= last_n else self.turns
        lines = []
        for t in recent:
            speaker_label = "Usuario" if t["role"] == "user" else "CYRA"
            lines.append(f"{speaker_label}: {t['text']}")
        return "\n".join(lines) if lines else "Ningún historial previo."
    
    def has_recent_response(self, text: str, tolerance: int = 3) -> bool:
        """Verificar si una respuesta idéntica o muy similar fue reciente."""
        if not text or not text.strip():
            return False
        
        normalized = text.strip().lower()
        recent_texts = [t["text"].lower() for t in self.turns[-tolerance:]]
        
        for rt in recent_texts:
            # Comparación simple de igualdad después de normalizar
            if normalized == rt:
                return True
            # Comparación de superposición de palabras clave
            words_normalized = set(normalized.split())
            words_recent = set(rt.split())
            if words_normalized and words_recent:
                overlap = words_normalized & words_recent
                if len(overlap) >= max(2, len(words_normalized) // 2):
                    return True
        return False
    
    def get_conversation_summary(self) -> str:
        """Obtener un resumen resumido de la conversación."""
        if not self.turns:
            return "Sin historial de conversación previo."
        
        # Contar turns por rol
        user_turns = [t for t in self.turns if t["role"] == "user"]
        cyra_turns = [t for t in self.turns if t["role"] != "user"]
        
        total_chars = sum(len(t["text"]) for t in self.turns)
        
        return (f"Conversación activa con {len(self.turns)} turnos "
                f"({len(user_turns)} del usuario, {len(cyra_turns)} de CYRA). "
                f"Total de caracteres: {total_chars}. "
                f"Última actividad: {self.turns[-1]['timestamp'] if self.turns else 'N/A'}")


# Instancia global de memoria de diálogo
_dialogue_memory: Optional[DialogueMemory] = None


def get_dialogue_memory() -> DialogueMemory:
    """Obtener o crear la instancia global de memoria de diálogo."""
    global _dialogue_memory
    if _dialogue_memory is None:
        _dialogue_memory = DialogueMemory()
    return _dialogue_memory


def add_conversation_turn(speaker: str, text: str, role: str = "user") -> None:
    """Añadir un turno a la memoria de diálogo (wrapper global)."""
    get_dialogue_memory().add_turn(speaker, text, role)


def get_conversation_context(last_n: int = 10) -> str:
    """Obtener contexto de conversación (wrapper global)."""
    return get_dialogue_memory().get_context(last_n)


def check_response_repetition(text: str, tolerance: int = 3) -> bool:
    """Verificar si la respuesta se repetiría (wrapper global)."""
    return get_dialogue_memory().has_recent_response(text, tolerance)


def get_conversation_summary() -> str:
    """Obtener resumen de conversación (wrapper global)."""
    return get_dialogue_memory().get_conversation_summary()