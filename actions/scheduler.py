# -*- coding: utf-8 -*-
"""
actions/scheduler.py — Programador de tareas para CYRA.

Delega al módulo recordatorios.py que tiene la implementación
completa con persistencia, alertas y recordatorios.
"""

from __future__ import annotations


def scheduler(parameters: dict, player=None, speak=None) -> str:
    """
    Programa tareas y recordatorios.

    Parámetros: los mismos que recordatorios.
    Delega a recordatorios.py para persistencia real.
    """
    try:
        from actions.recordatorios import recordatorios
        return recordatorios(parameters=parameters, player=player, speak=speak)
    except ImportError:
        return (
            "El módulo de recordatorios no está disponible en este momento. "
            "Por favor verifique que 'recordatorios.py' esté instalado."
        )
    except Exception as e:
        return f"Error al programar la tarea: {e}"


def start_runner(player=None, speak=None) -> None:
    """Inicia el runner de recordatorios en segundo plano."""
    try:
        from actions.recordatorios import start_runner
        start_runner(player=player)
    except Exception:
        pass
