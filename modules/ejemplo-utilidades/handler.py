# -*- coding: utf-8 -*-
"""Utilidades de ejemplo del sistema modular de CYRA (carga perezosa).

Sprint 3 — Adopción de `@cyra_tool` en el módulo escaparate.

Este módulo expone TRES formas de definir tools, en orden de preferencia:

  1) `version_modulo_v2(...)` — función decorada con `@cyra_tool`.
     Recibe kwargs nominales, devuelve dict, se audita sola, soporta
     dry-run, y su JSON Schema se infiere de la firma.

  2) `version_modulo(parameters: dict, ...)` — firma legacy, intacta.
     Sigue siendo el patrón que la mayoría de módulos CYRA usan hoy.

  3) `version_modulo_v2_sync(...)` — variante sync explícita que demuestra
     cómo envolver una función que NO acepta el dict de parameters
     sino kwargs nominales puros.

El módulo sigue siendo DESCUBRIMIENTO PEREZOSO: importar `handler` no carga
ninguna dependencia pesada, sólo cuando el loader resuelve una herramienta
específica se importa `actions.*` correspondiente.
"""
from __future__ import annotations

MODULE_VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# (1) Variante legacy — INTACTA para no romper nada.
# ---------------------------------------------------------------------------
def version_modulo(parameters: dict, player=None, speak=None) -> str:
    """Devuelve la versión y el estado del sistema modular (firma legacy)."""
    return (
        f"Sistema modular de CYRA activo. "
        f"Módulo 'ejemplo-utilidades' v{MODULE_VERSION} cargado en modo perezoso (lazy)."
    )


# ---------------------------------------------------------------------------
# (2) Variante v2 — adoptada con @cyra_tool.
# ---------------------------------------------------------------------------
def _version_modulo_impl(verbose: bool = False, language: str = "es") -> dict:
    """Implementación subyacente. Idéntica a la legacy, pero devuelve dict."""
    base = (
        f"Sistema modular de CYRA activo. "
        f"Módulo 'ejemplo-utilidades' v{MODULE_VERSION} (lazy)."
    )
    if not verbose:
        return {"ok": True, "data": base}
    extra = {
        "module_id": "ejemplo-utilidades",
        "module_version": MODULE_VERSION,
        "language": language,
        "lazy_loaded": True,
        "decorator_pattern": "@cyra_tool",
    }
    return {"ok": True, "data": base, "extras": extra}


# Aplicar el decorador perezoso: si el core no está, degradamos sin romper.
try:
    from core.tool_decorators import cyra_tool
    version_modulo_v2 = cyra_tool(
        name="version_modulo_v2",
        description=(
            "Devuelve la versión y estado del sistema modular de CYRA. "
            "Si verbose=True incluye detalles (id, language, lazy_loaded)."
        ),
        permissions=[],
        latency_hint="fast",
        dry_run_safe=True,
    )(_version_modulo_impl)
except Exception:  # noqa: BLE001
    version_modulo_v2 = _version_modulo_impl
