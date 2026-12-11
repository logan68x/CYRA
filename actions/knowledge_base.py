# -*- coding: utf-8 -*-
"""
actions/knowledge_base.py — Base de conocimiento local para CYRA.

Lee datos almacenados en memory/, conversations/ y knowledge/ para
responder consultas sin necesidad de acceso a internet.
"""

from __future__ import annotations
import os
import json
import glob
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def knowledge_base(parameters: dict, player=None) -> str:
    """
    Busca información en la base de conocimiento local de CYRA.

    Parámetros:
        query      (str)  – Término a buscar en los archivos locales
        category   (str)  – Categoría: 'memory' | 'conversations' | 'all'
        max_results(int)  – Máximo de resultados a devolver (default: 5)
    """
    from core.vault_knowledge import protect_vault
    if protect_vault():
        return "El Vault está en modo privado. Consultá desde el chat o micrófono local de CYRA."

    query       = parameters.get("query", "").strip().lower()
    category    = parameters.get("category", "all")
    max_results = int(parameters.get("max_results", 5))

    if not query:
        return "Error: se requiere un parámetro 'query' para buscar en la base de conocimiento."

    search_dirs: list[Path] = []

    if category in ("all", "memory"):
        search_dirs.append(_ROOT / "memory")
    if category in ("all", "conversations"):
        search_dirs.append(_ROOT / "conversations")
    if category in ("all", "knowledge"):
        search_dirs.append(_ROOT / "core" / "Knowledge")
    if category in ("all", "knowledge", "obsidian"):
        try:
            from actions.obsidian_indexer import get_vault_dir
            _vd = get_vault_dir()
            if _vd.exists():
                search_dirs.append(_vd)
        except Exception:
            pass

    results: list[str] = []

    for search_dir in search_dirs:
        if not search_dir.exists():
            continue
        for pattern in ("**/*.json", "**/*.txt", "**/*.md"):
            for filepath in search_dir.glob(pattern):
                try:
                    content = filepath.read_text(encoding="utf-8", errors="replace")
                    if query in content.lower():
                        # Extraer contexto alrededor del match
                        idx = content.lower().find(query)
                        start = max(0, idx - 100)
                        end   = min(len(content), idx + 300)
                        snippet = content[start:end].replace("\n", " ").strip()
                        rel_path = filepath.relative_to(search_dir)
                        results.append(f"📄 **{rel_path}**\n  ...{snippet}...")
                        if len(results) >= max_results:
                            break
                except Exception:
                    continue
            if len(results) >= max_results:
                break

    if not results:
        return f"No se encontró información sobre '{query}' en la base de conocimiento local."

    return (
        f"Encontré {len(results)} referencia(s) sobre *{query}* en el conocimiento local:\n\n"
        + "\n\n".join(results)
    )
