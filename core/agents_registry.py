# -*- coding: utf-8 -*-
"""
core/agents_registry.py
========================
Registro en vivo de los agentes de CYRA.

Lee el Vault de Obsidian en cada consulta para que CYRA SIEMPRA tenga la
versión canónica de su equipo. Cachea el índice 60 s para no martillar el disco.

Convención de archivos en `09-Agents/CYRA-Agents/`:
    CYRA-<Role>.md
    CYRA-Agents-Manifest.md
    CYRA-Agents-Roles-Matrix.md
    CYRA-Orchestrator.md, CYRA-Constitution-Guard.md, CYRA-Router-AI.md

Cada .md trae frontmatter YAML con `id`, `title`, `type`, `role`,
`tags`. El campo `role` es la llave lógica del agente.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

logger = logging.getLogger("CYRA.AgentsRegistry")

# Ruta canónica al Vault de Obsidian (la única fuente de verdad).
# Si en el host la app se ejecuta desde otra unidad se puede override via env.
import os
DEFAULT_VAULT = Path(
    os.environ.get(
        "CYRA_OBSIDIAN_VAULT",
        r"C:\Users\mabda\Documents\ObsidianVault",
    )
)
AGENTS_DIR_NAME = "CYRA-Agents"

CACHE_TTL_SECONDS = 60.0


@dataclass
class AgentRecord:
    role: str                       # ej: "coder"
    title: str                      # ej: "Coder"
    path: Path                      # ruta absoluta al .md
    id: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    version: str = "1.0"
    status: str = "active"
    body_excerpt: str = ""          # primeras ~400 chars (resumen)
    body_full: str = ""             # cuerpo completo (para búsqueda)


@dataclass
class AgentsIndex:
    vault: Path
    agents_dir: Path
    total: int = 0
    by_role: dict[str, AgentRecord] = field(default_factory=dict)
    by_category: dict[str, list[str]] = field(default_factory=dict)
    built_at: float = 0.0

    def roles(self) -> list[str]:
        return sorted(self.by_role.keys())

    def categories(self) -> dict[str, list[str]]:
        return {k: list(v) for k, v in self.by_category.items()}


_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.S)


def _parse_frontmatter(text: str) -> dict:
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return {}
    out = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


# Documentos que viven en `09-Agents/CYRA-Agents/` pero NO son agentes.
# Se excluyen del conteo y del listado de "agentes que trabajan para CYRA".
NON_AGENT_DOCS = {"manifest", "matrix", "agents-moc", "moc"}


def _is_agent(role: str, fm: dict) -> bool:
    """Filtra docs no-agente (manifest, matrix, MOC) que comparten el
    prefijo `CYRA-` pero no son agentes en sí mismos.
    """
    if role in NON_AGENT_DOCS:
        return False
    if fm.get("type") in {"agents-moc", "index", "manifest"}:
        return False
    return True


def _categorize(role: str) -> str:
    if role in {"orchestrator", "constitution-guard", "router-ai"}:
        return "coordinacion"
    if role in {"self-edit", "evaluator", "news-feed", "competition-runner"}:
        return "auto-mejora"
    return "capacidad"


def build_index(vault: Path = DEFAULT_VAULT, force: bool = False) -> AgentsIndex:
    agents_dir = vault / "09-Agents" / AGENTS_DIR_NAME
    idx = AgentsIndex(vault=vault, agents_dir=agents_dir)

    if not agents_dir.exists():
        logger.warning(f"No se encontró el directorio de agentes: {agents_dir}")
        return idx

    for md in sorted(agents_dir.glob("CYRA-*.md")):
        try:
            text = md.read_text(encoding="utf-8")
        except Exception as exc:
            logger.warning(f"No pude leer {md}: {exc}")
            continue
        fm = _parse_frontmatter(text)
        role = (fm.get("role") or md.stem.replace("CYRA-", "").lower()).strip()
        if not _is_agent(role, fm):
            continue
        title = fm.get("title") or md.stem.replace("CYRA-", "")
        # Cuerpo sin frontmatter
        body = _FRONTMATTER_RE.sub("", text, count=1).strip()
        # tags: manejar tanto "[a, b]" como "a, b"
        tags_raw = fm.get("tags") or ""
        if tags_raw.startswith("[") and tags_raw.endswith("]"):
            tags_raw = tags_raw[1:-1]
        tags = [t.strip().strip('"').strip("'") for t in tags_raw.split(",") if t.strip()]
        rec = AgentRecord(
            role=role,
            title=title,
            path=md,
            id=fm.get("id"),
            tags=tags,
            version=fm.get("version", "1.0"),
            status=fm.get("status", "active"),
            body_excerpt=body[:400],
            body_full=body,
        )
        idx.by_role[role] = rec
        cat = _categorize(role)
        idx.by_category.setdefault(cat, []).append(role)
    idx.total = len(idx.by_role)
    idx.built_at = time.time()
    return idx


class AgentsRegistry:
    """Acceso de alto nivel. Cachea el índice 60 s."""

    def __init__(self, vault: Path = DEFAULT_VAULT):
        self.vault = vault
        self._index: Optional[AgentsIndex] = None

    def _get_index(self, force: bool = False) -> AgentsIndex:
        now = time.time()
        if (
            force
            or self._index is None
            or (now - self._index.built_at) > CACHE_TTL_SECONDS
        ):
            self._index = build_index(self.vault, force=force)
        return self._index

    def list_agents(self) -> list[AgentRecord]:
        return list(self._get_index().by_role.values())

    def count(self) -> int:
        return self._get_index().total

    def categories(self) -> dict[str, list[str]]:
        return self._get_index().categories()

    def get(self, role: str) -> Optional[AgentRecord]:
        return self._get_index().by_role.get(role.lower())

    def search(self, query: str) -> list[AgentRecord]:
        import unicodedata
        def _normalize(s: str) -> str:
            # Quita acentos para búsqueda tolerante: código == codigo
            return "".join(
                c for c in unicodedata.normalize("NFD", s)
                if unicodedata.category(c) != "Mn"
            ).lower()
        q = _normalize((query or "").strip())
        if not q:
            return self.list_agents()
        results = []
        for rec in self._get_index().by_role.values():
            hay = _normalize(" ".join([
                rec.role, rec.title,
                " ".join(rec.tags),
                rec.body_excerpt,
                rec.body_full,
            ]))
            if q in hay:
                results.append(rec)
        return results

    def summary(self) -> dict:
        """Resumen apto para prompt de sistema."""
        idx = self._get_index()
        by_cat = idx.categories()
        return {
            "total": idx.total,
            "by_category": {k: len(v) for k, v in by_cat.items()},
            "roles": idx.roles(),
            "vault": str(idx.vault),
            "built_at": idx.built_at,
        }

    def as_system_prompt(self) -> str:
        """Bloque de texto que se inyecta en el system prompt para que
        CYRA sepa cuántos agentes tiene y qué hace cada uno.
        """
        idx = self._get_index()
        lines = [
            "## EQUIPO INTERNO DE AGENTES CYRA",
            f"Vivís con {idx.total} agentes documentados en tu Vault de Obsidian.",
            "Cuando te pregunten por ellos, usá `agent.agent_introspection` "
            "(count_agents, list_agents, describe_agent, search_agents, "
            "answer_about_agents) para buscar la información; NO improvises.",
            "",
            "### Coordinación",
        ]
        for r in idx.by_category.get("coordinacion", []):
            rec = idx.by_role[r]
            summary = self._short_summary(rec)
            lines.append(f"- **{rec.title}** (`{rec.role}`): {summary}")
        lines += ["", "### Capacidad social (roles humanos)"]
        for r in idx.by_category.get("capacidad", []):
            rec = idx.by_role[r]
            summary = self._short_summary(rec)
            lines.append(f"- **{rec.title}** (`{rec.role}`): {summary}")
        lines += ["", "### Auto-mejora"]
        for r in idx.by_category.get("auto-mejora", []):
            rec = idx.by_role[r]
            summary = self._short_summary(rec)
            lines.append(f"- **{rec.title}** (`{rec.role}`): {summary}")
        return "\n".join(lines)

    @staticmethod
    def _short_summary(rec: AgentRecord) -> str:
        """Primera línea útil del cuerpo (evita '# agent-x' o frontmatter)."""
        for line in rec.body_excerpt.splitlines():
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("---"):
                continue
            # Quitar prefijos tipo '**Rol:** ...' → mostrar el valor
            if s.lower().startswith("rol:"):
                s = s.split(":", 1)[1].strip()
            return s[:120]
        return ""

    def to_dict(self) -> dict:
        idx = self._get_index()
        return {
            "total": idx.total,
            "categories": idx.categories(),
            "agents": [asdict(r) | {"path": str(r.path)} for r in idx.by_role.values()],
        }


# Singleton de uso conveniente.
_default_registry: Optional[AgentsRegistry] = None


def get_registry(vault: Optional[Path] = None) -> AgentsRegistry:
    global _default_registry
    if vault is not None and (_default_registry is None or _default_registry.vault != vault):
        _default_registry = AgentsRegistry(vault)
    if _default_registry is None:
        _default_registry = AgentsRegistry()
    return _default_registry