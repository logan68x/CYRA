# -*- coding: utf-8 -*-
"""
actions/codebase.py — Análisis de código fuente para CYRA.

Redirige al módulo auto_programmer para análisis real del codebase,
con capacidad básica de estadísticas propias.
"""

from __future__ import annotations
import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def codebase(parameters: dict, player=None) -> str:
    """
    Analiza el codebase del proyecto CYRA u otro proyecto especificado.

    Parámetros:
        action      (str) – 'stats' | 'search' | 'explain' | 'analyze'
        query       (str) – Patrón o función a buscar/explicar
        path        (str) – Ruta del proyecto (default: raíz de CYRA)
    """
    action = parameters.get("action", "stats")
    query  = parameters.get("query", "")
    path   = Path(parameters.get("path", str(_ROOT)))

    # ── Intentar delegar a auto_programmer si está disponible ───────────────
    if action in ("explain", "analyze", "review"):
        try:
            from actions.auto_programmer import auto_programmer
            return auto_programmer(parameters, player=player)
        except Exception:
            pass

    # ── Estadísticas básicas del codebase ────────────────────────────────────
    if action == "stats":
        stats: dict[str, int] = {}
        total_lines = 0
        total_files = 0
        for ext in (".py", ".js", ".html", ".css", ".json"):
            count = 0
            lines = 0
            for fp in path.rglob(f"*{ext}"):
                if "__pycache__" in str(fp) or "_unused" in str(fp):
                    continue
                count += 1
                try:
                    lines += len(fp.read_text(encoding="utf-8", errors="replace").splitlines())
                except Exception:
                    pass
            stats[ext] = (count, lines)
            total_files += count
            total_lines += lines

        lines_report = "\n".join(
            f"  {ext}: {c} archivos, {l:,} líneas"
            for ext, (c, l) in stats.items() if c > 0
        )
        return (
            f"📊 **Estadísticas del codebase** en `{path.name}`:\n\n"
            f"{lines_report}\n\n"
            f"**Total: {total_files} archivos, {total_lines:,} líneas de código**"
        )

    # ── Búsqueda en el codebase ───────────────────────────────────────────────
    if action == "search" and query:
        results = []
        for fp in path.rglob("*.py"):
            if "__pycache__" in str(fp) or "_unused" in str(fp):
                continue
            try:
                lines = fp.read_text(encoding="utf-8", errors="replace").splitlines()
                for i, line in enumerate(lines, 1):
                    if query.lower() in line.lower():
                        rel = fp.relative_to(path)
                        results.append(f"  {rel}:{i}: {line.strip()}")
                        if len(results) >= 20:
                            break
            except Exception:
                pass
            if len(results) >= 20:
                break

        if not results:
            return f"No se encontró '{query}' en el codebase."
        return f"Resultados de búsqueda para '{query}':\n" + "\n".join(results)

    return f"Acción '{action}' no reconocida. Use: stats, search, explain, analyze."
