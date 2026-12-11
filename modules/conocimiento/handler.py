# -*- coding: utf-8 -*-
"""Handler del módulo de conocimiento (carga perezosa).

Sprint 4 — Adopción de `@cyra_tool` (Camino 1).
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# Legacy — INTACTAS.
# ---------------------------------------------------------------------------
def knowledge_base(parameters: dict, player=None, speak=None):
    from actions.knowledge_base import knowledge_base as _impl
    return _impl(parameters, player=player)


def query_document_pdf(parameters: dict, player=None, speak=None):
    from actions.pdf_processor import execute_query_document_pdf
    query = str((parameters or {}).get("query") or "")
    doc_ids = list((parameters or {}).get("doc_ids") or []) or None
    args_pdf = {"query": query, "doc_ids": doc_ids}
    result = execute_query_document_pdf(args_pdf, session_id="default")
    return result or "No encontré información relevante en los documentos PDF."


# ---------------------------------------------------------------------------
# v2 — adoptadas con @cyra_tool.
# ---------------------------------------------------------------------------
def _knowledge_base_v2_impl(action: str = "search", query: str = "",
                              limit: int = 5, source: str = "all") -> dict:
    """Consulta la base de conocimiento.

    Args:
        action: "search" | "list" | "add".
        query:  texto de búsqueda.
        limit:  máximo de resultados.
        source: "all" | "obsidian" | "pdf" | "memory".
    """
    from actions.knowledge_base import knowledge_base as _legacy
    params = {"action": action, "limit": limit, "source": source}
    if query:
        params["query"] = query
    out = _legacy(params, player=None)
    if isinstance(out, dict):
        return out
    return {"ok": True, "data": out}


def _query_document_pdf_v2_impl(query: str = "", doc_ids=None,
                                 top_k: int = 5) -> dict:
    """Consulta semántica sobre los PDFs del Vault."""
    from actions.pdf_processor import execute_query_document_pdf
    if not query:
        return {"ok": False, "error": "query es requerido"}
    doc_ids = list(doc_ids or []) or None
    args_pdf = {"query": query, "doc_ids": doc_ids, "top_k": top_k}
    result = execute_query_document_pdf(args_pdf, session_id="default")
    if not result:
        return {"ok": False, "data": "Sin resultados relevantes",
                "query": query}
    return {"ok": True, "data": result, "query": query}


try:
    from core.tool_decorators import cyra_tool

    knowledge_base_v2 = cyra_tool(
        name="knowledge_base_v2",
        description=(
            "Consulta la base de conocimiento: search, list, add. Acepta "
            "query, limit y source (all/obsidian/pdf/memory)."
        ),
        permissions=["filesystem"],
        latency_hint="medium",
        dry_run_safe=True,
    )(_knowledge_base_v2_impl)

    query_document_pdf_v2 = cyra_tool(
        name="query_document_pdf_v2",
        description=(
            "Búsqueda semántica sobre los PDFs indexados del Vault. "
            "Acepta query (requerido), doc_ids (filtro opcional), top_k."
        ),
        permissions=["filesystem"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_query_document_pdf_v2_impl)

except Exception:  # noqa: BLE001
    knowledge_base_v2 = _knowledge_base_v2_impl
    query_document_pdf_v2 = _query_document_pdf_v2_impl
