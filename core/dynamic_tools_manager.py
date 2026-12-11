"""
CYRA Dynamic Tools Manager — core/dynamic_tools_manager.py
============================================================
Administrador centralizado de herramientas creadas dinámicamente por CYRA
(Autoprogramación, Autoreparación y Herramientas Personalizadas).

Permite:
  1. Cargar herramientas dinámicas desde config/custom_tools.json al iniciar CYRA.
  2. Registrar/actualizar herramientas creadas por auto_programmer o tool_creator.
  3. Ejecutar dinámicamente cualquier herramienta registrada.
"""

from __future__ import annotations

import importlib
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("CYRA.DynamicTools")

BASE_DIR = Path(__file__).resolve().parent.parent
CUSTOM_TOOLS_FILE = BASE_DIR / "config" / "custom_tools.json"
ACTIONS_DIR = BASE_DIR / "actions"


def _ensure_custom_tools_file() -> Path:
    CUSTOM_TOOLS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not CUSTOM_TOOLS_FILE.exists():
        # Migrar desde actions/custom_tools.json si existe
        old_path = ACTIONS_DIR / "custom_tools.json"
        if old_path.exists():
            try:
                CUSTOM_TOOLS_FILE.write_text(old_path.read_text(encoding="utf-8"), encoding="utf-8")
            except Exception:
                CUSTOM_TOOLS_FILE.write_text("[]", encoding="utf-8")
        else:
            CUSTOM_TOOLS_FILE.write_text("[]", encoding="utf-8")
    return CUSTOM_TOOLS_FILE


def load_custom_tools_declarations() -> List[Dict[str, Any]]:
    """Carga todas las declaraciones de herramientas personalizadas guardadas."""
    file_path = _ensure_custom_tools_file()
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception as exc:
        logger.warning(f"[DynamicTools] Error cargando custom_tools.json: {exc}")
    return []


def save_custom_tool_declaration(tool_def: Dict[str, Any]) -> bool:
    """Guarda o actualiza la declaración de una herramienta personalizada."""
    file_path = _ensure_custom_tools_file()
    try:
        tools = load_custom_tools_declarations()
        tool_name = tool_def.get("name")
        if not tool_name:
            return False

        # Reemplazar versión previa si existía
        tools = [t for t in tools if t.get("name") != tool_name]
        tools.append(tool_def)

        file_path.write_text(json.dumps(tools, indent=2, ensure_ascii=False), encoding="utf-8")
        return True
    except Exception as exc:
        logger.error(f"[DynamicTools] Error guardando herramienta {tool_def.get('name')}: {exc}")
        return False


def execute_dynamic_tool(name: str, args: Dict[str, Any], player=None) -> Any:
    """
    Importa y ejecuta dinámicamente una herramienta guardada en actions/<name>.py.
    Acepta cualquier firma común: fn(args, player), fn(args), fn(**args).
    """
    try:
        # Asegurar que ACTIONS_DIR esté en sys.path
        str_actions = str(ACTIONS_DIR)
        if str_actions not in sys.path:
            sys.path.insert(0, str_actions)

        # Importar o recargar módulo
        module_name = f"actions.{name}"
        if module_name in sys.modules:
            module = importlib.reload(sys.modules[module_name])
        else:
            module = importlib.import_module(module_name)

        # Buscar la función objetivo (name, run, main, o primera función callable)
        target_fn = getattr(module, name, None) or getattr(module, "run", None) or getattr(module, "main", None)

        if not target_fn or not callable(target_fn):
            # Intentar encontrar cualquier callable exportado
            for attr in dir(module):
                if not attr.startswith("_"):
                    candidate = getattr(module, attr)
                    if callable(candidate) and candidate.__module__ == module.__name__:
                        target_fn = candidate
                        break

        if not target_fn:
            return f"Error: No se encontró función ejecutables en el módulo actions.{name}."

        # Invocar probando firmas comunes
        try:
            return target_fn(args, player=player)
        except TypeError:
            try:
                return target_fn(args)
            except TypeError:
                return target_fn(**args)

    except Exception as exc:
        logger.exception(f"[DynamicTools] Error ejecutando herramienta dinámica '{name}': {exc}")
        return f"Error de ejecución en herramienta '{name}': {exc}"
