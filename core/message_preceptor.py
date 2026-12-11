# -*- coding: utf-8 -*-
"""
core/message_preceptor.py
=========================
Capa de intercepción determinista que se ejecuta ANTES del LLM.

Es el equivalente conversacional del guardián de la Constitución, pero para
intención de alto impacto y baja ambigüedad. Resuelve tres problemas reales
reportados por el usuario:

1. **CYRA queda atrapada en el modo coach/psicóloga.**
   `core.mode_guard` detecta "salir del modo coach" y restablece el modo
   general ANTES de que el modelo lo procese. El modelo nunca llega a
   contestarlo, así que no puede "insistir" en ser coach.

2. **CYRA dice "no tengo registro" cuando sí lo tiene.**
   `core.memory_recall` busca en el historial completo por palabra clave y
   por fecha, y le inyecta los fragmentos al modelo como contexto
   obligatorio. Si no hay nada, se le indica que lo diga con honestidad.

3. **La lista de supermercado no existe aunque se dictó.**
   `core.shopping_list` persiste los productos en el Vault y responde con
   la lista cuando la pide.

Orden de evaluación (primero gana):
    1. Salida de modo  → `handle_message()` de mode_guard
    2. Lista de compras → shopping_list
    3. Recall → memory_recall (inyecta contexto, NO corta el flujo)
    4. Si nada aplica: pasar al LLM

Uso en el loop de mensajes de CYRA:

    from core.message_preceptor import preceptor
    handled = preceptor(user_text)
    if handled is not None:
        respond(handled["result"])      # cortar: no llamar al LLM
    else:
        context = recall_context(user_text)   # inyectar al prompt
        respond(llm(user_text, context))
"""
from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger("CYRA.Preceptor")


# ─────────────────────────────────────────────────────────────────────────────
# 1. Salida de modo
# ─────────────────────────────────────────────────────────────────────────────

def check_mode_exit(text: str) -> Optional[dict]:
    from core.mode_guard import handle_message
    return handle_message(text)


# ─────────────────────────────────────────────────────────────────────────────
# 2. Lista de compras
# ─────────────────────────────────────────────────────────────────────────────

_LIST_SHOW_RE = __import__("re").compile(
    r"\b(?:mostr(?:a|ame|ar)|le(?:e|eme|er)|ense(?:n|ñ)(?:a|ame|ar)|"
    r"qu(?:e|é)\s+(?:hay|tengo|tenés|tene)|"
    r"pas(?:a|ame|ar)|revis(?:a|ame|ar)|ab(?:r|ri)(?:e|me|o))\b"
    r"[^?]{0,40}?\b(?:lista|supermercado|compras)\b|"
    r"\blista\s+(?:de\s+)?(?:supermercado|compras|compra|mercado)\b",
    __import__("re").IGNORECASE,
)


def check_shopping_list(text: str) -> Optional[dict]:
    from core import shopping_list as sl

    if not sl.is_any_list_intent(text):
        return None

    import re as _re
    is_show = bool(_LIST_SHOW_RE.search(text or ""))

    if is_show:
        items = sl.get_items()
        if items:
            return {
                "handled": True,
                "kind": "shopping_list_show",
                "result": sl.render_list(),
                "items": items,
            }
        # Vacía: si el usuario está dictando productos, agregar.
        agregados = sl.add_from_text(text)
        if agregados:
            nombres = ", ".join(i["name"] for i in agregados)
            return {
                "handled": True,
                "kind": "shopping_list_add",
                "result": (
                    f"Listo, señor. Agregué a la lista: {nombres}.\n\n"
                    + sl.render_list()
                ),
                "items": agregados,
            }
        return {
            "handled": True,
            "kind": "shopping_list_empty",
            "result": sl.render_list(),
            "items": [],
        }

    # Orden de agregar (verbo de acción + producto)
    agregados = sl.add_from_text(text)
    if agregados:
        nombres = ", ".join(i["name"] for i in agregados)
        return {
            "handled": True,
            "kind": "shopping_list_add",
            "result": f"Agregado: {nombres}.\n\n" + sl.render_list(),
            "items": agregados,
        }
    return None


# ─────────────────────────────────────────────────────────────────────────────
# 3. Recall (inyecta contexto, no corta)
# ─────────────────────────────────────────────────────────────────────────────

def recall_context(text: str) -> str:
    """Devuelve el bloque de memoria para inyectar al prompt del LLM."""
    try:
        from core.knowledge_router import general_tool_request
        from core.speech_address import contact_check
        if general_tool_request(text) or contact_check(text):
            return ""
        from core import memory_recall as mr
        if not mr.is_recall_request(text) and not mr.extract_keywords(text):
            return ""
        result = mr.recall(text)
        return mr.format_recall(result)
    except Exception as exc:
        logger.warning(f"[Preceptor] recall falló: {exc}")
        return ""


# ─────────────────────────────────────────────────────────────────────────────
# Preceptor principal
# ─────────────────────────────────────────────────────────────────────────────

def preceptor(text: str) -> Optional[dict]:
    """
    Punto de entrada único.

    Devuelve None si el mensaje debe seguir el flujo normal (LLM).
    Devuelve {"handled": True, "result": str, ...} si ya se respondió.
    """
    text = (text or "").strip()
    if not text:
        return None

    # 1. Salida de modo (máxima prioridad: es un problema de estado, no de contenido)
    try:
        mode = check_mode_exit(text)
        if mode:
            mode["kind"] = "mode_exit"
            logger.info(f"[Preceptor] Salida de modo: {mode.get('skill_before')}")
            return mode
    except Exception as exc:
        logger.warning(f"[Preceptor] mode_guard falló: {exc}")

    # 2. Lista de compras
    try:
        shop = check_shopping_list(text)
        if shop:
            return shop
    except Exception as exc:
        logger.warning(f"[Preceptor] shopping_list falló: {exc}")

    return None


if __name__ == "__main__":
    import sys
    import json as _json
    q = " ".join(sys.argv[1:]) or "Quiero salir del modo coach"
    res = preceptor(q)
    if res:
        print(_json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print("-> pasa al LLM")
        ctx = recall_context(q)
        print("contexto:", ctx[:300] if ctx else "(vacío)")
