# -*- coding: utf-8 -*-
"""
actions/desktop.py — Control de escritorio virtual para CYRA.

Delega las operaciones de escritorio al módulo computer_control,
que es la implementación real y completa.
"""

from __future__ import annotations


def desktop_control(parameters: dict, player=None) -> str:
    """
    Controla el escritorio virtual del sistema operativo.

    Parámetros: los mismos que computer_control.
    Delega completamente a computer_control.py.
    """
    try:
        from actions.computer_control import computer_control
        return computer_control(parameters=parameters, player=player)
    except ImportError:
        return (
            "El módulo de control de escritorio (computer_control) no está disponible. "
            "Verifique que 'pyautogui' y 'pygetwindow' estén instalados."
        )
    except Exception as e:
        return f"Error en control de escritorio: {e}"
