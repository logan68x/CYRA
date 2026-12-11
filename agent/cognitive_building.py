"""Registro local del Edificio Cognitivo CYRA TECHNOLOGY."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from agent.company_orchestrator import AGENTS


_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "cognitive_building.json"
_NAME_PATTERN = re.compile(r"^[^<>\r\n]{2,60}$")
_COLOR_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")
_FLOOR_STYLES = {"standard", "futuristic", "minimal", "industrial", "nature", "executive"}
_OFFICE_STYLES = {"standard", "studio", "laboratory", "command", "library", "creative"}
_DECOR_ITEMS = {"desk", "screens", "plants", "library", "hologram", "sofa", "art", "server_rack"}

STANDARD_FLOOR_DESIGN = {
    "style": "standard", "wall_color": "#0b1820", "floor_color": "#071116",
    "accent_color": "#67e8f9", "grid": "3x3",
}
STANDARD_OFFICE_DESIGN = {
    "style": "standard", "wall_color": "#10212a", "floor_color": "#08151b",
    "accent_color": "#67e8f9", "decor": ["desk", "screens"],
}
SKILL_ASSIGNMENTS = {
    "strategy": ["grounded-citations", "humanizer", "cyra-instagram-campaign"],
    "copy": ["humanizer", "pretext", "cyra-instagram-campaign"],
    "visual": ["comfyui", "claude-design", "popular-web-designs"],
    "reels": ["youtube-content", "manim-video", "cyra-instagram-campaign"],
    "research": ["grounded-citations", "llm-wiki", "blogwatcher"],
    "knowledge_curator": ["obsidian", "document-to-action-items"],
    "browser_operator": ["computer-use", "cyra-browser-operator"],
    "security_director": ["systematic-debugging", "cyra-cybersecurity-defensive"],
    "appsec": ["codebase-inspection", "github-code-review", "cyra-cybersecurity-defensive"],
    "blue_team": ["systematic-debugging", "cyra-cybersecurity-defensive"],
    "threat_intel": ["grounded-citations", "blogwatcher", "cyra-cybersecurity-defensive"],
    "ai_security": ["codebase-inspection", "cyra-cybersecurity-defensive"],
}


def _load() -> dict[str, Any]:
    data = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("floors"), list):
        raise ValueError("El plano del Edificio Cognitivo no es válido.")
    return data


def _save(data: dict[str, Any]) -> None:
    temp_path = _CONFIG_PATH.with_suffix(".tmp")
    temp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp_path.replace(_CONFIG_PATH)


def building_snapshot() -> dict[str, Any]:
    """Devuelve pisos y oficinas enriquecidos con el registro real de agentes."""
    data = _load()
    specs = {agent.agent_id: agent for agent in AGENTS}
    registered_ids: set[str] = set()

    try:
        from actions.hermes_connector import hermes_status
        hermes = hermes_status()
    except Exception as exc:
        hermes = {"status": "offline", "error": str(exc)}
    try:
        from actions.comfyui_bridge import comfyui_status
        comfyui = comfyui_status()
    except Exception as exc:
        comfyui = {"api_online": False, "ready": False, "error": str(exc)}

    hermes_online = hermes.get("status") == "online"
    origin_labels = {
        "local": "Equipo interno de CYRA",
        "hermes": "Tercerizado por Hermes",
        "hybrid": "Colaboración externa",
    }

    try:
        from agent.office_chat import activity_snapshot
        activity = activity_snapshot()
    except Exception:
        activity = {}

    working = 0
    sleeping = 0

    for floor in data["floors"]:
        floor["design"] = {**STANDARD_FLOOR_DESIGN, **(floor.get("design") or {})}
        for office in floor.get("agents", []):
            office["design"] = {**STANDARD_OFFICE_DESIGN, **(office.get("design") or {})}
            agent_id = str(office.get("agent_id", ""))
            registered_ids.add(agent_id)
            spec = specs.get(agent_id)
            custom = bool(office.get("custom"))
            office["registered"] = spec is not None or custom
            origin = str(office.get("origin") or ("custom" if custom else "local"))
            office["origin_label"] = "Agente personalizado" if custom else origin_labels.get(origin, origin.title())
            office["is_contractor"] = origin == "hermes" or office.get("relationship") == "contractor"
            office["belongs_to_project"] = bool(office.get("project_member", origin == "local"))
            if custom:
                office["state"] = "available"
            elif office["is_contractor"]:
                office["state"] = "available" if hermes_online else "offline"
            else:
                office["state"] = "available" if spec else "offline"
            entry = activity.get(agent_id) or {}
            office["activity"] = {
                "state": entry.get("state", "sleeping"),
                "task": entry.get("task") or None,
                "last_activity": entry.get("last_activity", ""),
            }
            if entry.get("state") == "working":
                working += 1
            else:
                sleeping += 1
            if spec:
                office["responsibility"] = spec.responsibility
                office["approval"] = spec.approval
                office["tools"] = list(spec.tools)
                if "comfyui" in spec.tools:
                    office["comfyui_ready"] = bool(comfyui.get("ready"))
            elif custom:
                office["responsibility"] = office.get("responsibility") or office.get("prompt") or ""
                office["approval"] = office.get("approval") or "Sin aprobación requerida."
                office["tools"] = list(office.get("tools") or [])
            office["skills"] = SKILL_ASSIGNMENTS.get(agent_id, [])
            office["office_execution"] = ("Búsqueda pública con resultados guardados y asesoramiento con historial" if agent_id == "research" else "Asesoramiento con historial; las herramientas de la ficha no se ejecutan desde este chat")
            office["connected_office_tools"] = ["web_search"] if agent_id == "research" else []
            office["declared_tools"] = list(office.get("tools") or [])

    unassigned = [
        {"agent_id": agent.agent_id, "display_name": agent.name}
        for agent in AGENTS
        if agent.agent_id not in registered_ids
    ]
    return {
        "ok": True,
        "building": data.get("building", {}),
        "floors": sorted(data["floors"], key=lambda item: int(item.get("level", 0)), reverse=True),
        "states": data.get("agent_states", []),
        "privacy": data.get("privacy", {}),
        "agent_count": len(registered_ids),
        "contractor_count": sum(
            1 for floor in data["floors"] for office in floor.get("agents", [])
            if office.get("is_contractor")
        ),
        "activity_summary": {"working": working, "sleeping": sleeping},
        "runtime": {
            "cyra": {"status": "online", "label": "CYRA local"},
            "hermes": {**hermes, "label": "Hermes tercerizado"},
            "comfyui": {**comfyui, "label": "ComfyUI Desktop compartido"},
        },
        "unassigned_agents": unassigned,
    }


def rename_agent(agent_id: str, display_name: str) -> dict[str, Any]:
    """Cambia sólo el nombre visible; conserva la identidad técnica del agente."""
    agent_id = str(agent_id or "").strip()
    display_name = " ".join(str(display_name or "").split())
    if not _NAME_PATTERN.fullmatch(display_name):
        return {"ok": False, "error": "El nombre debe tener entre 2 y 60 caracteres válidos."}

    data = _load()
    for floor in data["floors"]:
        for office in floor.get("agents", []):
            if office.get("agent_id") == agent_id:
                office["display_name"] = display_name
                _save(data)
                return {"ok": True, "agent_id": agent_id, "display_name": display_name}
    return {"ok": False, "error": "Agente no encontrado en el edificio."}


def _safe_color(value: Any, fallback: str) -> str:
    value = str(value or "").strip()
    return value if _COLOR_PATTERN.fullmatch(value) else fallback


def update_floor_design(floor_id: str, design: dict[str, Any]) -> dict[str, Any]:
    """Edita únicamente la apariencia del piso; no cambia agentes ni permisos."""
    floor_id = str(floor_id or "").strip()
    design = design if isinstance(design, dict) else {}
    style = str(design.get("style") or "standard").strip().lower()
    if style not in _FLOOR_STYLES:
        style = "standard"
    value = {
        "style": style,
        "wall_color": _safe_color(design.get("wall_color"), STANDARD_FLOOR_DESIGN["wall_color"]),
        "floor_color": _safe_color(design.get("floor_color"), STANDARD_FLOOR_DESIGN["floor_color"]),
        "accent_color": _safe_color(design.get("accent_color"), STANDARD_FLOOR_DESIGN["accent_color"]),
        "grid": "3x3",
    }
    data = _load()
    for floor in data["floors"]:
        if floor.get("floor_id") == floor_id:
            floor["design"] = value
            _save(data)
            return {"ok": True, "floor_id": floor_id, "design": value}
    return {"ok": False, "error": "Piso no encontrado."}


def update_office_design(agent_id: str, design: dict[str, Any]) -> dict[str, Any]:
    """Guarda decoración segura de una oficina con una plantilla estándar."""
    agent_id = str(agent_id or "").strip()
    design = design if isinstance(design, dict) else {}
    style = str(design.get("style") or "standard").strip().lower()
    if style not in _OFFICE_STYLES:
        style = "standard"
    decor = [str(item) for item in (design.get("decor") or []) if str(item) in _DECOR_ITEMS][:8]
    value = {
        "style": style,
        "wall_color": _safe_color(design.get("wall_color"), STANDARD_OFFICE_DESIGN["wall_color"]),
        "floor_color": _safe_color(design.get("floor_color"), STANDARD_OFFICE_DESIGN["floor_color"]),
        "accent_color": _safe_color(design.get("accent_color"), STANDARD_OFFICE_DESIGN["accent_color"]),
        "decor": decor or list(STANDARD_OFFICE_DESIGN["decor"]),
    }
    data = _load()
    for floor in data["floors"]:
        for office in floor.get("agents", []):
            if office.get("agent_id") == agent_id:
                office["design"] = value
                _save(data)
                return {"ok": True, "agent_id": agent_id, "design": value}
    return {"ok": False, "error": "Oficina no encontrada."}


def create_custom_agent(name: str, office: str = "Oficina", prompt: str = "", floor_level: int = 1) -> dict[str, Any]:
    """Crea un agente personalizado (definido por el usuario con su propio prompt)."""
    name = " ".join(str(name or "").split())
    if not _NAME_PATTERN.fullmatch(name):
        return {"ok": False, "error": "El nombre debe tener entre 2 y 60 caracteres válidos."}
    office = " ".join(str(office or "").split())[:40] or "Oficina"
    prompt = " ".join(str(prompt or "").split())
    try:
        floor_level = int(floor_level)
    except (TypeError, ValueError):
        floor_level = 1

    data = _load()
    base_id = "custom_" + re.sub(r"[^a-z0-9]+", "_", name.lower().strip())[:28] or "custom_agent"
    existing_ids = {a.get("agent_id") for f in data.get("floors", []) for a in f.get("agents", [])}
    agent_id = base_id
    n = 2
    while agent_id in existing_ids:
        agent_id = f"{base_id}_{n}"
        n += 1

    floor = next((f for f in data["floors"] if int(f.get("level", 0)) == floor_level), None)
    if floor is None:
        floor_id = f"custom_f{floor_level}"
        floor = {
            "floor_id": floor_id, "level": floor_level, "name": f"Piso {floor_level}",
            "department": "Agentes personalizados", "description": "Agentes creados por el usuario.",
            "agents": [], "design": dict(STANDARD_FLOOR_DESIGN),
        }
        data["floors"].append(floor)

    taken = {(a.get("position", {}).get("x"), a.get("position", {}).get("y")) for a in floor.get("agents", [])}
    pos = None
    for y in range(3):
        for x in range(3):
            if (x, y) not in taken:
                pos = {"x": x, "y": y}
                break
        if pos:
            break
    if pos is None:
        pos = {"x": 0, "y": 0}

    agent = {
        "agent_id": agent_id, "display_name": name, "origin": "custom", "custom": True,
        "office": office, "position": pos, "responsibility": prompt,
    }
    floor["agents"].append(agent)
    _save(data)
    return {"ok": True, "agent": agent}


def delete_custom_agent(agent_id: str) -> dict[str, Any]:
    """Elimina solo agentes personalizados; los integrados no se pueden borrar."""
    agent_id = str(agent_id or "").strip()
    data = _load()
    for floor in data.get("floors", []):
        agents = floor.get("agents", [])
        for office in list(agents):
            if office.get("agent_id") == agent_id and office.get("custom"):
                agents.remove(office)
                _save(data)
                return {"ok": True, "agent_id": agent_id}
    return {"ok": False, "error": "Agente personalizado no encontrado (los integrados no se eliminan)."}
