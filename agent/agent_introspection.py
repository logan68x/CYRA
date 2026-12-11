# -*- coding: utf-8 -*-
"""
agent/agent_introspection.py
============================
API pública que CYRA invoca cuando el usuario pregunta por sus agentes.

CYRA debe:
  1. Saber cuántos agentes trabajan para ella.
  2. Saber qué hace cada uno.
  3. Poder buscar por nombre, rol o tag.
  4. Devolver un fragmento del Vault cuando hace falta (cita).

Funciones:
    count_agents() -> int
    list_agents(category=None) -> list[dict]
    describe_agent(name) -> dict
    search_agents(query) -> list[dict]
    answer_about_agents(question) -> str    ← lo que se muestra al usuario
    is_about_agents(prompt) -> bool        ← clasificador de intención
"""
from __future__ import annotations

import re
from typing import Optional

from core.agents_registry import AgentsRegistry, get_registry, AgentRecord

# ─────────────────────────────────────────────────────────────────────────────
# Detector de intención
# ─────────────────────────────────────────────────────────────────────────────

ABOUT_PATTERNS = [
    r"\bagentes?\b",
    r"\bequipo\b",
    r"\btrabaj(a|an|as)\s+para\s+(vos|ti|cyra)\b",
    r"\bcu[aá]nt(os|as)\s+(son|hay|tienes|tiene)\b.*\bagent",
    r"\bqu[eé]\s+(hace|saben|pueden)\s+(tus?|los?)\s+agent",
    r"\bcapacidades?\s+de\s+cyra\b",
    r"\bquipe?\b",  # typo frecuente de "equipo"
    r"\bteam\b",
    r"\bself[\s\-]?edit\b",
    r"\bevaluator\b",
    r"\bnews[\s\-]?feed\b",
    r"\bcompetition[\s\-]?runner\b",
    r"\borquestador\b",
    r"\bconstitution[-_ ]?guard\b",
    r"\brouter[-_ ]?ai\b",
]

_RE_ABOUT = re.compile("|".join(ABOUT_PATTERNS), re.IGNORECASE)


def is_about_agents(prompt: str) -> bool:
    return bool(_RE_ABOUT.search(prompt or ""))


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _rec_to_brief(rec: AgentRecord) -> dict:
    summary = ""
    for line in rec.body_excerpt.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("---"):
            continue
        if s.lower().startswith("rol:"):
            s = s.split(":", 1)[1].strip()
        summary = s[:140]
        break
    return {
        "role": rec.role,
        "title": rec.title,
        "id": rec.id,
        "tags": rec.tags,
        "version": rec.version,
        "status": rec.status,
        "path": str(rec.path),
        "excerpt": summary,
    }


def _read_full_body(rec: AgentRecord, max_chars: int = 2500) -> str:
    try:
        return rec.path.read_text(encoding="utf-8")[:max_chars]
    except Exception:
        return rec.body_excerpt


# ─────────────────────────────────────────────────────────────────────────────
# API pública
# ─────────────────────────────────────────────────────────────────────────────

def count_agents(reg: Optional[AgentsRegistry] = None) -> int:
    return (reg or get_registry()).count()


def list_agents(category: Optional[str] = None, reg: Optional[AgentsRegistry] = None) -> list[dict]:
    reg = reg or get_registry()
    idx = reg._get_index()
    roles = idx.roles()
    if category:
        roles = [r for r in roles if _categorize(r) == category.lower()]
    return [_rec_to_brief(idx.by_role[r]) for r in roles]


def _categorize(role: str) -> str:
    if role in {"orchestrator", "constitution-guard", "router-ai"}:
        return "coordinacion"
    if role in {"self-edit", "evaluator", "news-feed", "competition-runner"}:
        return "auto-mejora"
    return "capacidad"


def describe_agent(name_or_role: str, reg: Optional[AgentsRegistry] = None) -> Optional[dict]:
    """Devuelve la ficha completa de un agente o None si no existe."""
    reg = reg or get_registry()
    rec = reg.get(name_or_role)
    if not rec:
        # buscar por título aproximado
        for r in reg._get_index().by_role.values():
            if name_or_role.lower() in r.title.lower():
                rec = r
                break
    if not rec:
        return None
    return {
        **_rec_to_brief(rec),
        "body": _read_full_body(rec),
        "path": str(rec.path),
    }


def search_agents(query: str, reg: Optional[AgentsRegistry] = None) -> list[dict]:
    reg = reg or get_registry()
    return [_rec_to_brief(r) for r in reg.search(query)]


# ─────────────────────────────────────────────────────────────────────────────
# Respuesta legible para el usuario
# ─────────────────────────────────────────────────────────────────────────────

def answer_about_agents(question: str, reg: Optional[AgentsRegistry] = None) -> str:
    """
    Genera una respuesta en prosa sobre el equipo. Si la pregunta menciona
    un agente por nombre, devuelve la ficha; si pide un conteo, devuelve el
    conteo; si pide un listado, devuelve el listado categorizado.
    """
    from core.agent_activity_status import requested,respond
    if requested(question):return respond()
    reg = reg or get_registry()
    q = (question or "").lower()
    total = reg.count()

    # 1) ¿Pidió un agente específico?
    for rec in reg._get_index().by_role.values():
        if rec.role in q or rec.title.lower() in q:
            d = describe_agent(rec.role, reg)
            return _format_agent_card(d, total)

    # 2) ¿Pidió un conteo?
    if re.search(r"cu[aá]nt[oa]s?\s+(son|hay|tienes|tiene)", q):
        cats = reg.categories()
        return (
            f"Trabajan para mí **{total} agentes** documentados en mi Vault de Obsidian.\n\n"
            f"- **Coordinación** ({len(cats.get('coordinacion', []))}): "
            + ", ".join(cats.get("coordinacion", [])) + "\n"
            f"- **Capacidad social / roles humanos** ({len(cats.get('capacidad', []))}): "
            + ", ".join(cats.get("capacidad", [])) + "\n"
            f"- **Auto-mejora** ({len(cats.get('auto-mejora', []))}): "
            + ", ".join(cats.get("auto-mejora", [])) + "\n\n"
            f"Vault: `{reg.vault}\\09-Agents\\CYRA-Agents\\`.\n"
            f"Manifiesto: `CYRA-Agents-Manifest.md`."
        )

    # 3) ¿Pidió un listado?
    if re.search(r"(lista|listado|cu[aá]les|qui[eé]nes|dime)", q):
        return _format_categorized_list(reg)

    # 4) ¿Pidió qué hacen?
    if re.search(r"qu[eé]\s+(hace|saben|pueden|funciones)", q):
        return _format_categorized_list(reg, with_role_summary=True)

    # 5) Default: resumen ejecutivo
    return _format_categorized_list(reg, with_role_summary=True)


def _format_categorized_list(reg: AgentsRegistry, with_role_summary: bool = False) -> str:
    cats = reg.categories()
    lines = [f"Trabajan para mí **{reg.count()} agentes**:"]
    titles = {
        "coordinacion": "🧭 Coordinación",
        "capacidad": "👥 Capacidad social (roles humanos)",
        "auto-mejora": "🛠️ Auto-mejora",
    }
    for cat, roles in cats.items():
        lines.append(f"\n**{titles.get(cat, cat)}** ({len(roles)})")
        for r in roles:
            rec = reg._get_index().by_role[r]
            line = f"- **{rec.title}** (`{rec.role}`)"
            if with_role_summary:
                first = next((l.strip() for l in rec.body_excerpt.splitlines() if l.strip() and not l.startswith("#")), "")
                if first:
                    line += f": {first[:120]}"
            lines.append(line)
    return "\n".join(lines)


def _format_agent_card(d: Optional[dict], total: int) -> str:
    if not d:
        return "No encontré ese agente en mi equipo. Preguntame por otro o pedime el listado completo."
    body = d.get("body", "")
    # Extraemos una sección "tareas típicas" si existe
    tareas = ""
    m = re.search(r"##\s*Tareas t[ií]picas\s*\n(.*?)(?:\n##|\Z)", body, re.S | re.I)
    if m:
        tareas = m.group(1).strip()
    return (
        f"### {d['title']} (`{d['role']}`)\n\n"
        f"Forma parte de mi equipo de **{total} agentes**.\n\n"
        f"**Tareas típicas:**\n{tareas}\n\n"
        f"_Fuente: `{d['path']}`_"
    )


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import json
    import sys
    if len(sys.argv) > 1:
        q = " ".join(sys.argv[1:])
        if is_about_agents(q):
            print(answer_about_agents(q))
        else:
            print("(no parece una pregunta sobre agentes; intentando describe/search)")
            print(json.dumps(search_agents(q), ensure_ascii=False, indent=2)[:1500])
    else:
        print(f"Total agentes: {count_agents()}")
        print(f"Categorías: {get_registry().categories()}")