# -*- coding: utf-8 -*-
"""
core/shopping_list.py
=====================
Lista de compras persistente de CYRA.

PROBLEMA QUE RESUELVE
---------------------
En el Tablón de preguntas (19:52-19:55) el usuario pidió reiteradamente la
"lista de supermercado" y CYRA respondió que no la tenía guardada, cuando en
realidad había dictado productos ("arroz integral", "va a ser para el día
jueves") y CYRA incluso preguntó "¿Para qué día debo programar la tarea?".
Los productos se conversaron pero NUNCA se persistieron como lista.

Este módulo convierte la conversación en un artefacto consultable:
  - El usuario dicta productos → CYRA los agrega.
  - CYRA guarda en Obsidian (Vault canónico).
  - Cuando el usuario pide "la lista de supermercado", se lee de ahí.

DÓNDE SE GUARDA
---------------
Vault de Obsidian canónico: `03-CyRA_Docs/Listas/Lista de Compras.md`
(tambien acepta override con la variable de entorno CYRA_OBSIDIAN_VAULT)
"""
from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger("CYRA.ShoppingList")

VAULT = Path(
    os.environ.get("CYRA_OBSIDIAN_VAULT", r"C:\Users\mabda\Documents\ObsidianVault")
)
LIST_DIR = VAULT / "03-CyRA_Docs" / "Listas"
LIST_FILE = LIST_DIR / "Lista de Compras.md"
STATE_FILE = LIST_DIR / "lista_compras.json"


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFD", str(text or ""))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", t.lower()).strip()


# ─────────────────────────────────────────────────────────────────────────────
# Detección de intención
# ─────────────────────────────────────────────────────────────────────────────

_LIST_PATTERNS = [
    r"\blista\s+(?:de\s+)?(?:supermercado|compras|compra|mercado)\b",
    r"\blista\s+del?\s+supermercado\b",
    r"\b(?:supermercado|compras)\b",
    r"\bagrega(?:r)?\s+(?:a\s+)?la\s+lista\b",
    r"\banota(?:r)?\s+(?:en|para)\s+la\s+lista\b",
    r"\b(?:comprar|comprá)\b.*\blista\b",
    # "la lista" a secas, cuando el contexto es claramente la de compras.
    r"\b(?:mostrame|muestrame|leeme|leer|ensename|ensenar|buscame|buscar|"
    r"decime|dime|pasame|revisame|mirame|ver|viendo|revisar|mirar)\b"
    r"[^?]{0,20}?\bla\s+lista\b",
    r"\bla\s+lista\s+(?:de\s+)?(?:compras|del\s+supermercado)\b",
    r"\bque\s+(?:hay|tengo|tenes|tenés)\s+en\s+la\s+lista\b",
    r"\b(?:sacar|marcar)\s+(?:de\s+)?la\s+lista\b",
]

_LIST_RE = re.compile("|".join(_LIST_PATTERNS), re.IGNORECASE)

# Verbos de acción que agregan productos a la lista, aunque la frase NO
# mencione "lista" ni "supermercado". Ej: "Agregá arroz integral".
_ADD_VERBS = re.compile(
    r"^\s*(?:"
    r"(?:por\s+favor\s+)?"
    # Las tildes se normalizan antes, pero incluimos variantes por si acaso.
    r"(?:agrega|agregale|agregales|agregar|agregá|agregué|"
    r"anota|anotar|anotá|anote|"
    r"comprar|compra|compre|compré|comprá|"
    r"pon|poner|poné|puse|"
    r"sumar|suma|sumale|"
    r"faltan|falta)\b"
    r")",
    re.IGNORECASE,
)

_REMOVE_VERBS = re.compile(
    r"^\s*(?:por\s+favor\s+)?(?:sacar|saca|saque|saqué|quitar|quita|quite|quito|borrar|borra|eliminar|elimina)\b",
    re.IGNORECASE,
)

# Señales de que es claramente un producto (sustantivo, no verbo).
_PRODUCT_HINT = re.compile(
    r"\b(?:" +
    r"arroz|leche|huevo|huevos|carne|pollo|pescado|pasta|fideos|arroz|"
    r"pan|gaseosa|agua|vino|cerveza|cafe|te|yerba|azucar|harina|"
    r"manteca|miel|jamon|queso|atun|lata|congelado|verdura|fruta|"
    r"manzana|banana|limon|tomate|papa|zanahoria|cebolla|ajo|"
    r"detergente|cloro|suavizante|papel|higienico|shampoo|"
    r"jabon|crema|cepillo|pasta\s+dent|"
    r"leche\s+descremada|manteca|yogur|queso\s+crema"
    r")\b",
    re.IGNORECASE,
)


def is_add_request(text: str) -> bool:
    """True si el usuario está dictando productos para la lista."""
    t = text or ""
    if _LIST_RE.search(t):
        return False  # si menciona lista, el preceptor lo resuelve aparte
    # Verbo de acción al inicio del mensaje (normalizado, sin acentos)
    norm = _norm(t)
    if _ADD_VERBS.search(norm):
        return True
    return False


def is_shopping_list_request(text: str) -> bool:
    return bool(_LIST_RE.search(text or ""))


def is_any_list_intent(text: str) -> bool:
    return is_shopping_list_request(text) or is_add_request(text)


# ─────────────────────────────────────────────────────────────────────────────
# Estado
# ─────────────────────────────────────────────────────────────────────────────

def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"items": []}


def _save_state(state: dict) -> None:
    LIST_DIR.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = datetime.now().isoformat(timespec="seconds")
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _render_markdown(state: dict) -> str:
    items = state.get("items", [])
    pendientes = [i for i in items if not i.get("done")]
    hechos = [i for i in items if i.get("done")]

    lines = [
        "---",
        "id: cyra-shopping-list",
        'title: "Lista de Compras"',
        "type: shopping-list",
        "version: 1.0",
        "status: active",
        "authority: cyra-core",
        "source_path: 03-CyRA_Docs/Listas/Lista de Compras.md",
        f"updated: {datetime.now().strftime('%Y-%m-%d')}",
        "editable_by_cyra: true",
        "tags: [cyra, lista, compras, supermercado]",
        "indexable: true",
        'aliases: ["Lista de Compras", "Lista del Supermercado"]',
        "---",
        "",
        "# 🛒 Lista de Compras",
        "",
        "> Gestionada por CYRA. Se actualiza cuando el usuario dicta productos.",
        "",
        f"**Última actualización:** {state.get('updated_at', '—')}",
        "",
    ]

    if not items:
        lines += [
            "## Pendientes",
            "",
            "_Lista vacía. Decime qué querés comprar y lo agrego._",
            "",
        ]
        return "\n".join(lines)

    lines += ["## Pendientes", ""]
    if pendientes:
        for i in pendientes:
            nota = f" — *{i['note']}*" if i.get("note") else ""
            lines.append(f"- [ ] {i['name']}{nota}")
    else:
        lines.append("_Todo comprado._")
    lines.append("")

    if hechos:
        lines += ["## Comprado", ""]
        for i in hechos:
            lines.append(f"- [x] {i['name']}")
        lines.append("")

    return "\n".join(lines)


def _write_markdown(state: dict) -> None:
    LIST_DIR.mkdir(parents=True, exist_ok=True)
    LIST_FILE.write_text(_render_markdown(state), encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# API
# ─────────────────────────────────────────────────────────────────────────────

def get_items(include_done: bool = True) -> list[dict]:
    items = _load_state().get("items", [])
    if not include_done:
        items = [i for i in items if not i.get("done")]
    return items


def add_item(name: str, note: str = "") -> dict:
    """Agrega un producto a la lista. Devuelve el item agregado."""
    state = _load_state()
    name = str(name or "").strip()
    if not name:
        raise ValueError("El nombre del producto está vacío.")

    # Evitar duplicados (tolerante a acentos y mayúsculas)
    key = _norm(name)
    for it in state["items"]:
        if _norm(it["name"]) == key:
            return it  # ya estaba

    item = {
        "name": name,
        "note": note,
        "done": False,
        "added_at": datetime.now().isoformat(timespec="seconds"),
    }
    state["items"].append(item)
    _save_state(state)
    _write_markdown(state)
    logger.info(f"[ShoppingList] Agregado: {name}")
    return item


def remove_item(name: str) -> bool:
    state = _load_state()
    key = _norm(name)
    before = len(state["items"])
    state["items"] = [i for i in state["items"] if _norm(i["name"]) != key]
    if len(state["items"]) != before:
        _save_state(state)
        _write_markdown(state)
        return True
    return False


def mark_done(name: str, done: bool = True) -> bool:
    state = _load_state()
    key = _norm(name)
    found = False
    for it in state["items"]:
        if _norm(it["name"]) == key:
            it["done"] = done
            found = True
    if found:
        _save_state(state)
        _write_markdown(state)
    return found


def clear(only_done: bool = False) -> int:
    state = _load_state()
    before = len(state["items"])
    state["items"] = [] if not only_done else [i for i in state["items"] if not i.get("done")]
    removed = before - len(state["items"])
    _save_state(state)
    _write_markdown(state)
    return removed


def render_list() -> str:
    """Texto de la lista listo para mostrar al usuario."""
    items = get_items()
    if not items:
        return (
            "La lista de compras está vacía. "
            "Dime qué quieres comprar y la completo."
        )
    pendientes = [i for i in items if not i.get("done")]
    hechos = [i for i in items if i.get("done")]
    lines = ["Aquí tienes tu lista de compras:"]
    for i in pendientes:
        nota = f" ({i['note']})" if i.get("note") else ""
        lines.append(f"- {i['name']}{nota}")
    if hechos:
        lines.append("")
        lines.append("Ya comprados:")
        for i in hechos:
            lines.append(f"- {i['name']} ✓")
    lines.append("")
    lines.append(f"({len(pendientes)} pendiente{'s' if len(pendientes) != 1 else ''})")
    return "\n".join(lines)


def extract_items_from_text(text: str) -> list[str]:
    """
    Extrae productos de un texto dictado por el usuario.
    Maneja: "arroz integral", "Agregá leche y huevos", "comprar pan, queso".

    IMPORTANTE: si el texto es una CONSULTA (preguntar/ver la lista), no
    debe devolver nada. Detecta frases de consulta y devuelve lista vacía
    para que el preceptor la trate como "mostrar", no como "agregar".
    """
    t = _norm(text)

    if _REMOVE_VERBS.search(t):
        return []

    # Si el mensaje empieza con un verbo de acción claro ("agrega X"),
    # es un pedido de agregar, no una consulta.
    add_verb = bool(_ADD_VERBS.search(text or ""))

    # Si es una consulta pura, no hay nada que agregar.
    if not add_verb and _is_pure_query(t):
        return []

    # Verbos de acción que introducen productos
    t = re.sub(
        r"\b(agrega|agregar|agrega|anota|anotar|comprar|compra|compre|"
        r"pon|poner|sacar|saca|quita|quitar|sumar|suma|agregale|agregales)\b",
        " ",
        t,
    )
    # Quitar el marco de la lista
    t = re.sub(
        r"\b(?:a|en|para|la|el|los|las|de|con|del|al)\s+(?:mi\s+)?lista\b",
        " ",
        t,
    )
    t = re.sub(r"\b(?:de|del)\s+supermercado\b", " ", t)
    # Quitar frases de consulta que sobreviven
    t = re.sub(
        r"\b(?:quiero|quisiera|necesito|puedo|podes|mostrame|muestrame|"
        r"leeme|leer|enseniar|ensename|buscar|buscame|buscarme|"
        r"decime|dime|pasame|revisar|revisame|revisa|mirar|mirame|"
        r"que hay|que tengo|que tenes|que tenés|hay|tenés|tienes|tengo)\b",
        " ",
        t,
    )
    # Quitar toda la gramática sobrante — PERO conservar la conjunción " y "
    # porque separa productos distintos ("leche y huevos" -> dos items).
    t = re.sub(
        r"\b(?:que|de|del|la|el|los|las|un|una|unos|unas|en|con|para|"
        r"por|o|a|al|es|era|son|fue|algun|alguna|ya|lo|me|te|se|nos)\b",
        " ",
        t,
    )
    t = re.sub(r"[^a-z0-9\s]", ",", t)

    # Separar conjunciones " y " en productos distintos ANTES de partir.
    parts = [p.strip() for p in re.split(r"[,;]|\s+y\s+", t) if p.strip()]
    out = []
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip()
        # Descartar ruido
        if len(p) < 3 or p in {"y", "o", "u", "e", "el", "la", "los", "las", "un", "una", "unos", "unas"}:
            continue
        # Descartar verbos de consulta que se colaron
        if p in _NOT_A_PRODUCT:
            continue
        out.append(p)
    return out


# Verbos/fórmulas que indican que el usuario CONSULTA, no dicta.
_QUERY_MARKERS = (
    "quiero que me muestres", "quiero que me muestre", "quisiera ver",
    "quiero ver", "quiero mostrar", "quiero que muestre", "quiero leer",
    "quiero que me lea", "mostrame", "muestrame", "leeme", "leer", "ensename",
    "ensenar", "buscame", "buscar", "decime cual", "decime que",
    "que hay", "que tengo", "que tenes", "cual es la lista",
    "pasame la lista", "revisame la lista", "mirame la lista",
    "la lista que", "tenes la lista", "tengo la lista",
    "ya habias iniciado", "ya la habias", "que habiamos",
    "es lo que", "esta la lista", "esta vacia", "esta vacio",
    "saber que hay", "saber que tengo", "saber cual",
    "a ver que", "fijate si", "fijate que",
)

# Palabras que NUNCA son un producto (ruido de gramática).
_NOT_A_PRODUCT = {
    "mostrar", "muestre", "muestres", "mostro", "ver", "veo", "vi",
    "leer", "leeme", "leamos", "leerla", "leela",
    "buscar", "busque", "busques", "buscame", "busco", "busquemos",
    "decir", "decime", "dime", "diga", "digamos", "saber", "se",
    "tener", "tengo", "tenes", "tiene", "tenga", "hay", "he",
    "revisar", "revisa", "revise", "revisame", "miro", "mirame",
    "fijate", "fijarse", "chequear", "controlar", "consultar",
    "mostrarme", "mostrarmela", "enser", "ensenar", "enseriale",
}


def _is_pure_query(t: str) -> bool:
    """True si el texto es una consulta sobre la lista (no un pedido de agregar)."""
    for marker in _QUERY_MARKERS:
        if marker in t:
            return True
    return False


def add_from_text(text: str) -> list[dict]:
    """Agrega todos los productos detectados en un texto. Devuelve los agregados."""
    agregados = []
    for prod in extract_items_from_text(text):
        try:
            item = add_item(prod)
            if item:
                agregados.append(item)
        except Exception as exc:
            logger.warning(f"[ShoppingList] No pude agregar '{prod}': {exc}")
    return agregados