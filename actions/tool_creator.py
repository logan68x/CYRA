import json
import os
import sys
from pathlib import Path
from datetime import datetime


def _get_vault_tools_dir() -> Path:
    """Devuelve la carpeta 11-Skills del ObsidianVault donde se guardan
    los registros de herramientas. Usa obsidian_config.json si existe,
    si no usa ObsidianVault como default."""
    try:
        base = Path(__file__).resolve().parent.parent
        cfg_file = base / "config" / "obsidian_config.json"
        if cfg_file.exists():
            cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
            vault = Path(cfg.get("vault_path", ""))
            folder = cfg.get("tool_registry_folder", "11-Skills")
            if vault and vault.exists():
                skills_dir = vault / folder
                skills_dir.mkdir(parents=True, exist_ok=True)
                return skills_dir
    except Exception:
        pass
    # Fallback: ObsidianVault/11-Skills
    fallback = Path.home() / "Documents" / "ObsidianVault" / "11-Skills"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def tool_creator(parameters: dict, player=None, speak=None) -> str:
    """
    Creates and registers a new tool dynamically.
    """
    tool_name = parameters.get("tool_name", "")
    description = parameters.get("description", "")
    parameters_schema_str = parameters.get("parameters_schema", "{}")
    python_code = parameters.get("python_code", "")

    if not all([tool_name, description, python_code]):
        return "Error: Faltan parámetros obligatorios (tool_name, description, python_code)."

    try:
        # 1. Guardar el código Python de la herramienta
        actions_dir = Path(__file__).parent
        tool_file = actions_dir / f"{tool_name}.py"
        tool_file.write_text(python_code, encoding="utf-8")

        # 2. Parsear las propiedades del schema
        try:
            import ast
            properties = ast.literal_eval(parameters_schema_str)
            if not isinstance(properties, dict):
                properties = {}
        except Exception:
            try:
                properties = json.loads(parameters_schema_str)
            except Exception:
                properties = {}

        new_tool_def = {
            "name": tool_name,
            "description": description,
            "parameters": {
                "type": "OBJECT",
                "properties": properties,
                "required": list(properties.keys())
            }
        }

        # 3. Guardar la definición en custom_tools.json (Persistencia centralizada)
        try:
            from core.dynamic_tools_manager import save_custom_tool_declaration
            save_custom_tool_declaration(new_tool_def)
        except Exception as _stm_err:
            print(f"[ToolCreator] Error guardando custom tool: {_stm_err}")

        # 4. Guardar registro .md en ObsidianVault/11-Skills (donde corresponde)
        try:
            skills_dir = _get_vault_tools_dir()
            md_file = skills_dir / f"Registro_{tool_name}.md"
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            md_content = f"""---
title: Registro - {tool_name}
type: tool-registry
created: {now_str}
tags:
  - herramienta
  - cyra
  - tool-creator
---

# Herramienta: `{tool_name}`

## Descripción
{description}

## Parámetros
```json
{json.dumps(properties, indent=2, ensure_ascii=False)}
```

## Registrada en
- Archivo: `actions/{tool_name}.py`
- custom_tools.json: ✅
- Fecha: {now_str}
"""
            md_file.write_text(md_content, encoding="utf-8")
            print(f"[ToolCreator] Registro guardado en: {md_file}")
        except Exception as md_err:
            print(f"[ToolCreator] No se pudo guardar el registro .md: {md_err}")

        # 5. Inyectar dinámicamente en el array TOOL_DECLARATIONS en memoria (main.py)
        main_module = sys.modules.get('__main__')
        if main_module and hasattr(main_module, 'TOOL_DECLARATIONS'):
            main_module.TOOL_DECLARATIONS = [t for t in main_module.TOOL_DECLARATIONS if t.get("name") != tool_name]
            main_module.TOOL_DECLARATIONS.append(new_tool_def)

        # 6. Forzar la reconexión de CYRA para que cargue la nueva herramienta
        if player and hasattr(player, "on_config_saved"):
            from threading import Timer
            def delayed_reload():
                try:
                    player.on_config_saved({})
                except Exception:
                    pass
            Timer(1.5, delayed_reload).start()
            return f"Herramienta '{tool_name}' programada e instalada con éxito. Registro guardado en ObsidianVault/11-Skills. Reiniciando módulos cognitivos..."

        return f"Herramienta '{tool_name}' creada exitosamente. Registro en ObsidianVault/11-Skills. Requiere reinicio manual."

    except Exception as e:
        return f"Error crítico al intentar programar la herramienta: {str(e)}"
