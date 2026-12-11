# -*- coding: utf-8 -*-
"""
core/tool_decorators.py — Decoradores para tools de CYRA (v1.0)

OBJETIVO
========
Estandarizar la firma de las herramientas que CYRA expone al LLM. Hoy cada
acción devuelve texto plano, no genera JSON Schema automáticamente, no se
autodescubre, no se audita, no controla dry-run, no controla permisos.

Con `@cyra_tool(...)` el desarrollador DECLARA:

    @cyra_tool(
        name="enviar_whatsapp",
        description="Envía un mensaje de WhatsApp a un contacto",
        requires_secrets=["whatsapp_session"],
        permissions=["network", "write"],
        dry_run_safe=True,
        latency_hint="fast",
    )
    async def enviar_whatsapp(contacto: str, mensaje: str) -> dict:
        ...

Y automáticamente obtiene:

  - JSON schema (compatible Gemini / OpenAI / Ollama)
  - Auditoría en logs/audit.jsonl con args redactados
  - Dry-run: si `safety.dry_run` está activo, no ejecuta y devuelve preview
  - Latencia medida
  - Catch de excepciones → resultado {ok: False, error: "..."}
  - Atributo `_cyra_tool_def` para que module_registry pueda descubrirlo

COMPATIBILIDAD
==============
- El módulo es 100% ADITIVO. Importarlo no cambia comportamiento de ningún
  handler existente.
- Las tools existentes que NO usen el decorador siguen funcionando igual.
- El módulo carga perezoso: si pydantic/inspect no están, degrada a esquema
  básico a partir de `__annotations__`.
"""
from __future__ import annotations

import asyncio
import functools
import inspect
import json
import logging
import time
from dataclasses import dataclass, field, asdict
from typing import Any, Callable, Optional

_LOG = logging.getLogger("cyra.tool_decorators")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[tool_decorators] %(levelname)s %(message)s"))
    _LOG.addHandler(_h)
    _LOG.setLevel(logging.INFO)


# ---------------------------------------------------------------------------
# Mapeo Python type → JSON Schema type (fallback si pydantic no está).
# ---------------------------------------------------------------------------
_TYPE_MAP = {
    str: "STRING",
    int: "INTEGER",
    float: "NUMBER",
    bool: "BOOLEAN",
    list: "ARRAY",
    dict: "OBJECT",
    type(None): "NULL",
}


def _annotation_to_schema(annotation: Any) -> dict:
    """Convierte una anotación de tipo Python a un dict JSON Schema-ish (Gemini)."""
    if annotation is inspect.Parameter.empty:
        return {"type": "STRING"}
    # Si la anotación quedó como string (PEP 563 / `from __future__ import annotations`
    # o firmas definidas en otro módulo), intentar resolverla.
    if isinstance(annotation, str):
        try:
            import typing as _typing
            annotation = eval(annotation, _typing.__dict__)  # noqa: S307 — controlado
        except Exception:
            return {"type": "STRING"}
    origin = getattr(annotation, "__origin__", None)
    if origin in (list, list):
        return {"type": "ARRAY", "items": {"type": "STRING"}}
    if origin in (dict, dict):
        return {"type": "OBJECT"}
    if origin is type(Optional) or (getattr(annotation, "__args__", None) and type(None) in annotation.__args__):
        # Optional[X] → tomar el primer tipo real.
        args = [a for a in annotation.__args__ if a is not type(None)]
        if args:
            return _annotation_to_schema(args[0])
    return {"type": _TYPE_MAP.get(annotation, "STRING")}


def _func_to_schema(fn: Callable) -> dict:
    """Genera parameters schema estilo Gemini Live a partir de la firma."""
    try:
        # eval_str=True para resolver anotaciones que son strings por PEP 563
        # (`from __future__ import annotations`) o string annotations explícitas.
        try:
            sig = inspect.signature(fn, eval_str=True)
        except (NameError, TypeError, ValueError):
            # Si la evaluación falla (anotación dinámica), caer a signature normal.
            sig = inspect.signature(fn)
    except (ValueError, TypeError):
        return {"type": "OBJECT", "properties": {}, "required": []}
    properties: dict = {}
    required: list = []
    for name, p in sig.parameters.items():
        if name in {"self", "cls", "parameters", "player", "speak",
                    "kwargs", "args"}:
            continue
        if p.kind in (inspect.Parameter.VAR_POSITIONAL,
                      inspect.Parameter.VAR_KEYWORD):
            continue
        prop = _annotation_to_schema(p.annotation)
        default = p.default
        if default is not inspect.Parameter.empty:
            try:
                # Solo serializables
                json.dumps(default)
                prop["default"] = default
            except (TypeError, ValueError):
                pass
            prop["nullable"] = False
        else:
            required.append(name)
            prop["nullable"] = False
        properties[name] = prop
    return {"type": "OBJECT", "properties": properties, "required": required}


# ---------------------------------------------------------------------------
# Definición inmutable de una tool.
# ---------------------------------------------------------------------------
@dataclass
class ToolDef:
    name: str
    description: str
    parameters: dict
    returns: str = "text"
    permissions: list[str] = field(default_factory=list)
    latency_hint: str = "fast"   # fast | medium | slow
    requires_secrets: list[str] = field(default_factory=list)
    dry_run_safe: bool = False
    fn: Optional[Callable] = field(default=None, repr=False, compare=False)

    def to_declaration(self) -> dict:
        """Declaración estilo Gemini Live."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }

    def as_dict(self) -> dict:
        d = asdict(self)
        d.pop("fn", None)
        return d


# ---------------------------------------------------------------------------
# Auditoría y dry-run helpers.
# ---------------------------------------------------------------------------
def _audit_event(tool_name: str, *, ok: bool, duration_ms: float,
                 error: Optional[str] = None, args: Optional[dict] = None,
                 dry_run: bool = False) -> None:
    try:
        from core import audit
        evt = {
            "category": "tool_call",
            "tool": tool_name,
            "ok": ok,
            "duration_ms": round(float(duration_ms), 2),
        }
        if dry_run:
            evt["dry_run"] = True
        if args is not None:
            evt["args_keys"] = sorted(list(args.keys()))
        if error:
            evt["error"] = str(error)[:500]
        audit.log_event(**evt)
    except Exception as e:  # noqa: BLE001
        _LOG.debug("audit falló para %s: %s", tool_name, e)


def _dry_run_active() -> bool:
    try:
        from core.config_registry import get_registry
        v = get_registry().get("safety.dry_run", False)
        return bool(v)
    except Exception:
        return False


def _secrets_available(required: list[str]) -> tuple[bool, list[str]]:
    """Devuelve (all_ok, missing)."""
    if not required:
        return True, []
    try:
        from core.config_registry import get_registry
        reg = get_registry()
        missing = [s for s in required if not reg.get_secret(s)]
        return (not missing), missing
    except Exception:
        return False, list(required)


# ---------------------------------------------------------------------------
# El decorador principal.
# ---------------------------------------------------------------------------
def cyra_tool(*, name: Optional[str] = None, description: str = "",
              permissions: Optional[list[str]] = None,
              requires_secrets: Optional[list[str]] = None,
              latency_hint: str = "fast",
              dry_run_safe: bool = False,
              returns: str = "text") -> Callable:
    """Decorador que estandariza una tool CYRA.

    Uso:
        @cyra_tool(description="Hace X", requires_secrets=["gemini_api_key"])
        def mi_tool(x: int, y: str = "hola") -> dict:
            return {"ok": True, "data": x}

    El wrapper generado:
      1. Acepta tanto kwargs como un dict posicional (compatibilidad con
         `handler_fn(parameters: dict, ...)` que ya usa CYRA).
      2. Audita cada llamada (categoría=tool_call).
      3. Si safety.dry_run=True, NO ejecuta y devuelve un preview.
      4. Si faltan secrets requeridos, devuelve error claro sin ejecutar.
      5. Captura excepciones y las devuelve como {ok: False, error}.
      6. Mide duración y la reporta.
    """
    def deco(fn: Callable) -> Callable:
        tool_name = name or fn.__name__
        schema = _func_to_schema(fn)
        defn = ToolDef(
            name=tool_name,
            description=description or (fn.__doc__ or "").strip(),
            parameters=schema,
            returns=returns,
            permissions=list(permissions or []),
            latency_hint=latency_hint,
            requires_secrets=list(requires_secrets or []),
            dry_run_safe=dry_run_safe,
            fn=fn,
        )

        sig = inspect.signature(fn)
        params = list(sig.parameters.values())

        @functools.wraps(fn)
        def wrapper(*call_args, **call_kwargs):
            # ── Normalizar argumentos: aceptar dict posicional O kwargs
            args_dict: dict[str, Any] = {}
            positional_dict: Optional[dict] = None
            if call_args and isinstance(call_args[0], dict):
                positional_dict = call_args[0]
            # Set de parámetros reales que la función acepta.
            accepted_names = {p.name for p in params}
            has_parameters_kwarg = "parameters" in accepted_names
            has_player_or_speak = bool({"player", "speak"} & accepted_names)

            if has_parameters_kwarg and positional_dict is not None \
                    and not call_kwargs:
                # Caso legacy: def fn(parameters: dict, player=None, speak=None)
                # Pasamos el dict entero como `parameters=...` y dejamos
                # que el filtro deje solo lo que el resto de la firma acepte.
                call_kwargs = {"parameters": positional_dict}
            elif positional_dict is not None:
                args_dict = dict(positional_dict)

            # Sumar kwargs nominales.
            args_dict.update(call_kwargs)

            # ── Comprobar secrets requeridos
            ok_secrets, missing = _secrets_available(defn.requires_secrets)
            if not ok_secrets:
                _audit_event(tool_name, ok=False, duration_ms=0.0,
                             error=f"missing_secrets: {missing}", args=args_dict)
                return {
                    "ok": False,
                    "error": f"missing_secrets: {missing}",
                    "tool": tool_name,
                    "hint": "Configure las claves en Configuración o api_keys.json.",
                }

            # ── Dry-run
            if _dry_run_active() and defn.dry_run_safe:
                preview = {
                    "ok": True,
                    "dry_run": True,
                    "tool": tool_name,
                    "would_execute_with": args_dict,
                }
                _audit_event(tool_name, ok=True, duration_ms=0.0,
                             args=args_dict, dry_run=True)
                return preview

            # ── Filtrar kwargs que la función no acepta (compatibilidad)
            filtered = {k: v for k, v in args_dict.items() if k in accepted_names}

            # ── Invocar (sync o async)
            t0 = time.perf_counter()
            try:
                if asyncio.iscoroutinefunction(fn):
                    out = asyncio.run(fn(**filtered))
                else:
                    out = fn(**filtered)
                duration = (time.perf_counter() - t0) * 1000.0
                ok = True
                if isinstance(out, dict):
                    ok = out.get("ok", True) is not False
                _audit_event(tool_name, ok=ok, duration_ms=duration,
                             args=args_dict)
                if isinstance(out, dict):
                    return out
                return {"ok": ok, "data": out, "tool": tool_name}
            except Exception as e:  # noqa: BLE001
                duration = (time.perf_counter() - t0) * 1000.0
                _audit_event(tool_name, ok=False, duration_ms=duration,
                             error=f"{type(e).__name__}: {e}", args=args_dict)
                return {
                    "ok": False,
                    "error": f"{type(e).__name__}: {e}",
                    "tool": tool_name,
                }

        # Atributos que el module_registry / dispatch puede leer.
        wrapper._cyra_tool_def = defn  # type: ignore[attr-defined]
        wrapper._is_cyra_tool = True     # type: ignore[attr-defined]
        try:
            functools.update_wrapper(wrapper, fn)
        except Exception:
            pass
        return wrapper

    return deco


# ---------------------------------------------------------------------------
# Helpers para introspección.
# ---------------------------------------------------------------------------
def is_cyra_tool(obj: Any) -> bool:
    return callable(obj) and getattr(obj, "_is_cyra_tool", False)


def get_tool_def(obj: Any) -> Optional[ToolDef]:
    if is_cyra_tool(obj):
        return getattr(obj, "_cyra_tool_def", None)
    return None


def discover_tools_from_module(module_path: str) -> list[ToolDef]:
    """Descubre todas las `@cyra_tool` definidas en un módulo dado."""
    import importlib
    try:
        mod = importlib.import_module(module_path)
    except Exception as e:
        _LOG.debug("discover_tools_from_module(%s) falló: %s", module_path, e)
        return []
    out: list[ToolDef] = []
    for name in dir(mod):
        if name.startswith("_"):
            continue
        obj = getattr(mod, name, None)
        if is_cyra_tool(obj):
            defn = get_tool_def(obj)
            if defn:
                out.append(defn)
    return out


__all__ = [
    "cyra_tool", "ToolDef",
    "is_cyra_tool", "get_tool_def",
    "discover_tools_from_module",
]
