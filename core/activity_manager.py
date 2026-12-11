# -*- coding: utf-8 -*-
"""
core/activity_manager.py — Gestor de cola de actividades, tareas y rutinas en segundo plano para CYRA.

Permite que cuando el usuario hable o escriba por chat:
1. CYRA pause cualquier actividad o tarea en curso y la coloque en su COLA de pendientes.
2. Priorice de inmediato la atención al usuario por voz o chat.
3. Notifique con su humor sarcástico/elegante que dejó una tarea pendiente que retomará después.
4. Reanude automáticamente las tareas pendientes una vez concluida la interacción con el usuario.
"""
from __future__ import annotations
import threading
import time
from typing import Any, Callable, Dict, List, Optional
from datetime import datetime

_lock = threading.RLock()

# Actividad actual en ejecución
_current_activity: Optional[Dict[str, Any]] = None

# Cola de actividades pospuestas/pendientes
_activity_queue: List[Dict[str, Any]] = []

# Historial de actividades completadas
_completed_activities: List[Dict[str, Any]] = []

# Callbacks para notificación a la UI
_ui_callback: Optional[Callable[[str, str], None]] = None


def set_ui_callback(cb: Callable[[str, str], None]) -> None:
    """Registra un callback (tipo, mensaje) para actualizar la UI."""
    global _ui_callback
    _ui_callback = cb


def start_activity(name: str, activity_type: str = "tarea", details: Optional[Dict[str, Any]] = None, resume_fn: Optional[Callable] = None) -> Dict[str, Any]:
    """Registra el inicio de una actividad/tarea en segundo plano."""
    global _current_activity
    with _lock:
        activity = {
            "id": f"act_{int(time.time()*1000)}",
            "name": name,
            "type": activity_type,
            "details": details or {},
            "status": "en_ejecucion",
            "started_at": datetime.now().isoformat(),
            "resume_fn": resume_fn
        }
        _current_activity = activity
        return activity


def complete_current_activity(result: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Marca la actividad actual como completada."""
    global _current_activity
    with _lock:
        if _current_activity:
            _current_activity["status"] = "completada"
            _current_activity["completed_at"] = datetime.now().isoformat()
            _current_activity["result"] = result
            _completed_activities.append(_current_activity)
            act = _current_activity
            _current_activity = None
            return act
        return None


def pause_and_queue_current_activity(reason: str = "Interrupción del usuario") -> Optional[Dict[str, Any]]:
    """Pausa la actividad actual y la inserta al frente de la cola de pendientes."""
    global _current_activity
    with _lock:
        if _current_activity and _current_activity.get("status") == "en_ejecucion":
            _current_activity["status"] = "en_pausa"
            _current_activity["paused_at"] = datetime.now().isoformat()
            _current_activity["pause_reason"] = reason
            paused = _current_activity
            _activity_queue.insert(0, paused)
            _current_activity = None
            return paused
        return None


def get_current_activity() -> Optional[Dict[str, Any]]:
    """Devuelve la actividad actualmente en ejecución si existe."""
    with _lock:
        return dict(_current_activity) if _current_activity else None


def get_pending_queue() -> List[Dict[str, Any]]:
    """Devuelve una copia de la lista de actividades pendientes en cola."""
    with _lock:
        return [dict(a) for a in _activity_queue]


def pop_next_activity() -> Optional[Dict[str, Any]]:
    """Extrae la siguiente actividad de la cola para ser reanudada."""
    global _current_activity
    with _lock:
        if _activity_queue:
            next_act = _activity_queue.pop(0)
            next_act["status"] = "reanudada"
            next_act["resumed_at"] = datetime.now().isoformat()
            _current_activity = next_act
            return next_act
        return None


def clear_all_activities() -> None:
    """Limpia la cola y la actividad actual."""
    global _current_activity
    with _lock:
        _current_activity = None
        _activity_queue.clear()


def get_interruption_context(user_text: str = "") -> Optional[str]:
    """
    Si hay una actividad activa, la pausa y devuelve el contexto
    que se inyecta en el prompt de Gemini para que CYRA avise que dejó
    pendiente la tarea con su toque sarcástico y priorice al usuario.
    """
    paused = pause_and_queue_current_activity(reason=f"Mensaje del usuario: {user_text[:50]}")
    if not paused:
        return None

    task_name = paused.get("name", "tarea en segundo plano")
    task_type = paused.get("type", "actividad")

    prompt_clause = (
        f"\n[INTERRUPCIÓN PRIORITARIA DEL USUARIO — COLA DE ACTIVIDADES]\n"
        f"Estabas ejecutando la siguiente {task_type}: '{task_name}'.\n"
        f"Como el usuario te habló o escribió, tu prioridad número 1 es atenderlo A ÉL.\n"
        f"REGLA OBLIGATORIA: Pausaste '{task_name}' y la guardaste en tu COLA de pendientes.\n"
        f"En tu respuesta, responde prioritariamente a lo que te pide el usuario, pero haz una mención "
        f"breve, elegante y con tu típico sarcasmo/humor británico avisando que dejaste en pausa '{task_name}' "
        f"y que la retomarás apenas termines con él (ej: 'Pausé mi análisis de {task_name} para atender su solicitud, señor... la retomo enseguida').\n"
        f"[FIN DEL AVISO DE INTERRUPCIÓN]\n"
    )
    return prompt_clause
