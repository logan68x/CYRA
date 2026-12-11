# -*- coding: utf-8 -*-
"""
actions/qa_board_tool.py — Herramienta para consultar el Tablón de Preguntas y Respuestas.
Permite a CYRA auditar el registro de preguntas del usuario, validar cuáles ya fueron
respondidas (con su tilde y hora exacta) y autocorregrise si detecta dudas o repeticiones.
"""
from __future__ import annotations
from memory import qa_board


def consultar_tablon_preguntas(parameters: dict | None = None, player=None, **kwargs) -> str:
    """
    Consulta el Tablón de Control Cognitivo con las preguntas recientes del usuario,
    su hora exacta de formulación y el tilde con hora en que fueron respondidas.
    """
    params = parameters or {}
    limit = int(params.get("limit", 10))
    stats = qa_board.get_stats()
    entries = qa_board.get_board_entries(limit=limit)
    
    if not entries:
        return "El tablón de preguntas está actualmente vacío. No hay preguntas registradas en esta sesión."

    lines = [
        f"📋 TABLÓN COGNITIVO ({stats['answered']}/{stats['total']} respondidas):"
    ]
    for e in entries:
        q = e.get("question", "")
        asked = e.get("asked_at", "")
        status = e.get("status", "pending")
        if status == "answered":
            ans_time = e.get("answered_at", "")
            prev = e.get("answer_preview", "")
            lines.append(f"✔ [{asked} -> {ans_time}] \"{q}\"")
            if prev:
                lines.append(f"    Respuesta: {prev}")
        else:
            lines.append(f"⏳ [{asked}] \"{q}\" (PENDIENTE)")

    return "\n".join(lines)
