# -*- coding: utf-8 -*-
"""
actions/query_document_pdf.py — Adaptador/Wrapper para consultas RAG en PDFs.

Redirige todas las consultas hacia actions.file_processor o actions.pdf_processor.
"""

from __future__ import annotations
from actions.file_processor import file_processor


def query_document_pdf(parameters: dict, player=None) -> str:
    """
    Wrapper que adapta las llamadas a query_document_pdf hacia file_processor.
    """
    doc_ids = parameters.get("doc_ids", [])
    query = parameters.get("query", "")
    file_path = parameters.get("file_path", "")

    if not file_path and doc_ids:
        file_path = doc_ids[0]

    params = {
        "file_path": file_path,
        "action": "extract_text" if not query else "summarize",
        "query": query
    }

    return file_processor(params, player=player)