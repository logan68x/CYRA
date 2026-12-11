# -*- coding: utf-8 -*-
"""core/module_registry.py — Sistema modular de funcionalidades de CYRA.

Permite "anexar" capacidades como módulos independientes (carpeta `modules/`)
sin tocar `main.py`. Cada módulo declara sus herramientas y la `feature`/plan
que las desbloquea. La carga es PEREZOSA (solo se importa el handler cuando se
ejecuta la herramienta), lo que mantiene el arranque rápido y la base Free
liviana.

Formato de un módulo (`modules/<id>/module.yaml`):
    id: ejemplo-utilidades
    name: "Utilidades de ejemplo"
    description: "Descripción corta."
    version: 1.0.0
    feature: chat            # feature de config.plans (gate por plan)
    enabled: true            # opcional: kill switch individual
    tools:
      - name: version_modulo
        description: "Devuelve la versión del sistema modular."
        handler: handler.version_modulo   # <archivo_sin_ext>.<funcion> dentro del módulo
        parameters:
          type: OBJECT
          properties: {}
          required: []

La `feature` debe existir en `config.plans.ALL_FEATURES` (o ser una feature
nueva declarada allí) y estar incluida en el plan del usuario; de lo contrario
el módulo queda desactivado.

EXTENSIONES v1.1
================
- `module_health(module)` → estado de salud de las herramientas del módulo
  (OK / missing_secret / disabled / error), integrable con `core/health.py`.
- `audit_dispatch(...)` → envoltorio que loguea cada despacho de tool al
  audit log estructurado (vía `core.audit`) sin acoplar el handler.

Ambas extensiones son NO-BLOQUEANTES: si los submódulos no existen o fallan,
el loader sigue funcionando como antes.
"""
from __future__ import annotations

import importlib.util
import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable, Optional

try:
    import yaml
except Exception:  # pragma: no cover - fallback sin PyYAML
    yaml = None

_LOG = logging.getLogger("cyra.module_registry")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[module_registry] %(levelname)s %(message)s"))
    _LOG.addHandler(_h)
    _LOG.setLevel(logging.INFO)

BASE_DIR = Path(__file__).resolve().parent.parent
MODULES_DIR = BASE_DIR / "modules"

_lock = threading.Lock()
_modules_cache: Optional[list[dict]] = None
_handler_cache: dict[str, Callable] = {}


def _default_plan() -> str:
    """Plan instalado actual, con fallback a Free."""
    try:
        from config.license_manager import installed_plan
        return installed_plan()
    except Exception:
        return "Free"


def discover_modules(force: bool = False) -> list[dict]:
    """Escanea `modules/*/module.yaml` (salta `_template`) y devuelve los módulos."""
    global _modules_cache
    if _modules_cache is not None and not force:
        return _modules_cache
    with _lock:
        if _modules_cache is not None and not force:
            return _modules_cache
        found: list[dict] = []
        if MODULES_DIR.exists():
            for manifest in sorted(MODULES_DIR.rglob("module.yaml")):
                if "_template" in manifest.parts:
                    continue
                try:
                    if yaml is not None:
                        data = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
                    else:
                        import json
                        data = json.loads(manifest.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if not isinstance(data, dict) or not data.get("id") or not data.get("tools"):
                    continue
                data["_dir"] = manifest.parent
                data["_path"] = manifest
                found.append(data)
        _modules_cache = found
        return _modules_cache


def module_enabled(module: dict, plan: str | None = None) -> bool:
    """Activo por plan o por una autorización comercial del portal."""
    if module.get("enabled") is False:
        return False
    if module.get("license_product") == "cyra-retrato-vivo":
        from config.portrait_module import status
        return status()["enabled"]
    if module.get("license_product") == "cyra-realista":
        from config.realistic_module import status
        return status()["enabled"]
    plan = plan or _default_plan()
    feature = module.get("feature")
    if not feature:
        return False
    try:
        from config.plans import has_feature
        if has_feature(plan, feature):
            return True
        from config.session import load_session
        session = load_session() or {}
        module_ids = {str(value) for value in session.get("modules", [])}
        granted_features = {str(value) for value in session.get("moduleFeatures", [])}
        return str(module.get("id") or "") in module_ids or str(feature) in granted_features
    except Exception:
        return False


def enabled_modules(plan: str | None = None) -> list[dict]:
    """Módulos habilitados para el plan dado."""
    plan = plan or _default_plan()
    return [m for m in discover_modules() if module_enabled(m, plan)]


def _tool_declaration(tool: dict) -> dict:
    """Normaliza la declaración de una herramienta al esquema de Gemini Live."""
    parameters = tool.get("parameters")
    if not isinstance(parameters, dict):
        parameters = {}
    parameters.setdefault("type", "OBJECT")
    parameters.setdefault("properties", {})
    parameters.setdefault("required", [])
    return {
        "name": str(tool.get("name") or "").strip(),
        "description": str(tool.get("description") or "").strip(),
        "parameters": parameters,
    }


def tool_declarations(plan: str | None = None) -> list[dict]:
    """Declaraciones de herramientas de los módulos habilitados para el plan.

    Las tools con ``declare: false`` son "solo handler": su declaración ya vive en
    `TOOL_DECLARATIONS` (main.py) y aquí solo se registra el handler para el
    despacho perezoso. No se emiten para no duplicarlas en la superficie.
    """
    decls: list[dict] = []
    for module in enabled_modules(plan):
        for tool in module.get("tools", []):
            if not isinstance(tool, dict) or not tool.get("name"):
                continue
            if tool.get("declare") is False:
                continue
            decls.append(_tool_declaration(tool))
    return decls


def _import_handler(module: dict, tool: dict) -> Optional[Callable]:
    """Importa (lazy) el archivo del módulo y devuelve la función del handler."""
    handler = str(tool.get("handler") or "").strip()
    if not handler:
        return None
    if "." in handler:
        file_stem, func_name = handler.rsplit(".", 1)
    else:
        file_stem, func_name = "handler", handler
    file_stem = file_stem.strip() or "handler"
    func_name = func_name.strip()
    if not func_name:
        return None

    module_dir = Path(module.get("_dir") or (MODULES_DIR / str(module.get("id") or "")))
    candidate = module_dir / f"{file_stem}.py"
    if not candidate.exists():
        return None

    mod_id = f"cyra_module_{module.get('id')}_{file_stem}"
    try:
        spec = importlib.util.spec_from_file_location(mod_id, str(candidate))
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception:
        return None
    return getattr(mod, func_name, None)


def resolve_mcp_tool(tool_name: str) -> Optional[Callable]:
    """Resuelve lazy una herramienta MCP con prefijo `mcp__` vía core.mcp_client."""
    if not isinstance(tool_name, str) or not tool_name.startswith("mcp__"):
        return None
    try:
        from core.mcp_client import make_mcp_tool_callable
        return make_mcp_tool_callable(tool_name)
    except Exception:
        return None


def resolve_module_tool(tool_name: str) -> Optional[Callable]:
    """Resuelve (importando lazy) el handler de una herramienta de módulo o MCP, o None."""
    if tool_name in _handler_cache:
        return _handler_cache[tool_name]
    for module in discover_modules():
        for tool in module.get("tools", []):
            if isinstance(tool, dict) and tool.get("name") == tool_name:
                handler = _import_handler(module, tool)
                if handler is not None and callable(handler):
                    _handler_cache[tool_name] = handler
                    return handler
                return None
    mcp_handler = resolve_mcp_tool(tool_name)
    if callable(mcp_handler):
        return mcp_handler
    return None


def is_module_tool_allowed(plan: str, tool_name: str) -> Optional[bool]:
    """None si no es herramienta de módulo ni MCP conocida; True/False según plan."""
    for module in discover_modules():
        for tool in module.get("tools", []):
            if isinstance(tool, dict) and tool.get("name") == tool_name:
                return module_enabled(module, plan)
    if isinstance(tool_name, str) and tool_name.startswith("mcp__"):
        try:
            from core.mcp_client import mcp_tool_policy
            policy = mcp_tool_policy(tool_name, plan=plan)
            if policy.get("known"):
                return bool(policy.get("allowed"))
            return False
        except Exception:
            return False
    return None


def list_mcp_servers(plan: str | None = None) -> list[dict]:
    """Lista los servidores MCP configurados en config/mcp_servers.json."""
    try:
        from core.mcp_client import list_configured_servers
        return list_configured_servers(plan=plan)
    except Exception:
        return []


def mcp_health() -> dict:
    """Devuelve estado ligero del bus MCP sin ejecutar binarios externos."""
    try:
        from core.mcp_client import mcp_health as _mcp_health
        return _mcp_health()
    except Exception as exc:
        return {"sdk_installed": False, "enabled_servers": 0, "error": str(exc)}


def list_modules(plan: str | None = None) -> list[dict]:
    """Estado de todos los módulos para el plan dado (útil para UI / reportes)."""
    plan = plan or _default_plan()
    out: list[dict] = []
    for module in discover_modules():
        tools = [t.get("name") for t in module.get("tools", []) if isinstance(t, dict)]
        out.append({
            "id": module.get("id"),
            "name": module.get("name"),
            "description": module.get("description"),
            "version": module.get("version"),
            "feature": module.get("feature"),
            "enabled": module_enabled(module, plan),
            "tools": tools,
        })
    return out


# ---------------------------------------------------------------------------
# EXTENSIONES v1.1 — healthcheck por módulo y auditoría de despacho.
# ---------------------------------------------------------------------------
def _safe_call(fn, default, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as e:  # nunca propagar al loader
        _LOG.debug("safe_call(%s) falló: %s", getattr(fn, "__name__", fn), e)
        return default


def module_health(module: dict) -> dict:
    """Devuelve el estado de salud de un módulo.

    Estructura:
        {
            "id": "whatsapp-secretary",
            "enabled": True,
            "feature": "whatsapp",
            "handler_status": {"whatsapp_secretary": "ok", ...},
            "missing_secrets": ["telegram_bot_token"],
            "ok": True/False,
            "errors": [...],
        }

    `core.health` se inyecta perezoso para evitar ciclos.
    """
    mod_id = str(module.get("id") or "")
    feature = module.get("feature")
    enabled = bool(module_enabled(module))
    handler_status: dict[str, str] = {}
    missing_secrets: list[str] = []
    errors: list[str] = []

    # 1. Comprobar handler resoluble para cada tool.
    for tool in module.get("tools", []):
        if not isinstance(tool, dict):
            continue
        name = str(tool.get("name") or "").strip()
        if not name:
            continue
        try:
            handler = _import_handler(module, tool)
            handler_status[name] = "ok" if callable(handler) else "error: handler not found"
            if not callable(handler):
                errors.append(f"{name}: handler no resuelto")
        except Exception as e:  # noqa: BLE001
            handler_status[name] = f"error: {type(e).__name__}"
            errors.append(f"{name}: {e}")

    # 2. Comprobar secrets requeridos vía ConfigRegistry.
    try:
        from core.config_registry import get_registry  # local import: evita ciclos
        registry = get_registry()
        for req in module.get("requires_secrets", []) or []:
            if not registry.get_secret(req):
                missing_secrets.append(str(req))
    except Exception as e:
        _LOG.debug("module_health: registry no disponible (%s)", e)

    # 3. Comprobar servicio externo declarado (opcional: módulo puede
    # declarar `service: telegram` para cross-check con core.health).
    svc = module.get("service")
    if svc:
        try:
            from core.health import service_status  # perezoso
            st = service_status(str(svc))
            if not st.get("ok"):
                errors.append(f"service:{svc} no disponible ({st.get('detail', '')})")
        except Exception:
            pass  # core.health no está disponible aún

    ok = enabled and not missing_secrets and not errors
    return {
        "id": mod_id,
        "enabled": enabled,
        "feature": feature,
        "handler_status": handler_status,
        "missing_secrets": missing_secrets,
        "ok": ok,
        "errors": errors,
    }


def audit_dispatch(tool_name: str, *,
                   module_id: Optional[str] = None,
                   args: Optional[dict] = None,
                   result: Optional[Any] = None,
                   ok: bool = True,
                   duration_ms: Optional[float] = None,
                   error: Optional[str] = None) -> None:
    """Envuelve un despacho de tool al audit log. NO-BLOQUEANTE.

    Si `core.audit` no existe o falla, el loader sigue funcionando.
    """
    try:
        from core import audit as _audit  # type: ignore
        event = {
            "category": "tool_call",
            "tool": tool_name,
            "module": module_id,
            "ok": ok,
        }
        if args is not None:
            # Redactar secretos obvios antes de loguear.
            safe_args = {
                k: ("***" if isinstance(k, str) and _looks_like_secret(k) else v)
                for k, v in args.items()
            }
            event["args"] = safe_args
        if duration_ms is not None:
            event["duration_ms"] = round(float(duration_ms), 2)
        if error:
            event["error"] = str(error)[:500]
        if result is not None and not ok:
            event["result_preview"] = str(result)[:500]
        _audit.log_event(**event)
    except Exception as e:  # nunca romper el flujo por auditoría
        _LOG.debug("audit_dispatch no pudo escribir: %s", e)


_SECRET_HINTS = ("api_key", "token", "secret", "password", "key")


def _looks_like_secret(key: str) -> bool:
    k = str(key).lower()
    return any(h in k for h in _SECRET_HINTS)


def dispatch_module_tool(tool_name: str, parameters: dict,
                         *, player=None, speak=None) -> Any:
    """Despacha una herramienta de módulo con auditoría y latencia.

    Reemplaza el patrón disperso:
        handler = resolve_module_tool(name)
        if callable(handler): handler(parameters, player=player, speak=speak)

    Envuelve el llamado con:
      - medición de duración
      - log a audit (categoría=tool_call)
      - captura de excepción → resultado de error legible
    """
    handler = resolve_module_tool(tool_name)
    if not callable(handler):
        # Identificar el módulo dueño para auditoría.
        mod_id: Optional[str] = None
        for module in discover_modules():
            for tool in module.get("tools", []):
                if isinstance(tool, dict) and tool.get("name") == tool_name:
                    mod_id = str(module.get("id") or "")
                    break
            if mod_id:
                break
        audit_dispatch(tool_name, module_id=mod_id, args=parameters,
                       ok=False, error="handler not resolvable")
        return {"ok": False, "error": f"handler no encontrado para '{tool_name}'"}

    mod_id = None
    for module in discover_modules():
        for tool in module.get("tools", []):
            if isinstance(tool, dict) and tool.get("name") == tool_name:
                mod_id = str(module.get("id") or "")
                break
        if mod_id:
            break

    t0 = time.perf_counter()
    try:
        out = handler(parameters or {}, player=player, speak=speak) if player is not None or speak is not None \
              else handler(parameters or {})
        duration_ms = (time.perf_counter() - t0) * 1000.0
        ok = True
        if isinstance(out, dict):
            ok = out.get("ok", True) is not False
        audit_dispatch(tool_name, module_id=mod_id, args=parameters,
                       result=out, ok=ok, duration_ms=duration_ms)
        return out
    except Exception as e:  # noqa: BLE001
        duration_ms = (time.perf_counter() - t0) * 1000.0
        audit_dispatch(tool_name, module_id=mod_id, args=parameters,
                       ok=False, duration_ms=duration_ms, error=str(e))
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
