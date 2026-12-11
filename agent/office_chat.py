"""Oficinas del Edificio Cognitivo: actividad real (trabajando/durmiendo),
conversación con cada agente y documentación completa en Obsidian.

Toda comunicación entre el usuario y los agentes queda registrada en:
    <Vault>/CYRA_Agents/Conversaciones/<agente>_<fecha>.md
y el estado operativo de cada oficina en <Vault>/CYRA_Agents/Actividad.md.

El estado de actividad también se persiste en config/agent_activity.json para
que el panel del Edificio Cognitivo muestre qué agente está trabajando y cuál
está durmiendo sin necesidad de escanear el Vault en cada consulta.
"""
from __future__ import annotations

import json
import re
import unicodedata
import threading
from functools import wraps
from datetime import datetime
from pathlib import Path
from typing import Any

from agent.company_orchestrator import AGENTS

_AGENTS_BY_ID = {agent.agent_id: agent for agent in AGENTS}

_ACTIVE_REQUESTS=set()
_REQUEST_LOCK=threading.RLock()

_ACTIVITY_FILE = Path(__file__).resolve().parent.parent / "config" / "agent_activity.json"

_PENDING_STATES = {"PENDING", "IN_PROGRESS", "EN_PROGRESO", "ASIGNADA"}
_FINAL_STATES = {"COMPLETED", "COMPLETADA", "DONE", "RESUELTA", "CERRADA", "FINALIZADA"}

_FRONTMATTER_FIELDS = ("agente", "oficina", "proyecto", "estado", "fecha")


def _synchronized(function):
    @wraps(function)
    def call(*args,**kwargs):
        with _REQUEST_LOCK:return function(*args,**kwargs)
    return call

def _vault_dir() -> Path:
    from actions.obsidian_brain import get_vault_dir
    return Path(str(get_vault_dir()))


def _agents_dir() -> Path:
    path = _vault_dir() / "CYRA_Agents"
    path.mkdir(parents=True, exist_ok=True)
    (path / "Conversaciones").mkdir(parents=True, exist_ok=True)
    return path


def _slug(text: str, limit: int = 60) -> str:
    text = unicodedata.normalize("NFKD", str(text or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()
    return text[:limit] or "encargo"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


def _office_from_building(agent_id: str) -> str:
    try:
        path = Path(__file__).resolve().parent.parent / "config" / "cognitive_building.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for floor in data.get("floors", []):
            for office in floor.get("agents", []):
                if office.get("agent_id") == agent_id:
                    return str(office.get("office") or "Oficina")
    except Exception:
        pass
    return "Oficina"


def _agent_meta(agent_id: str) -> dict:
    spec = _AGENTS_BY_ID.get(agent_id)
    if spec is not None:
        return {
            "agent_id": agent_id,
            "name": spec.name,
            "office": _office_from_building(agent_id),
            "responsibility": spec.responsibility,
            "approval": spec.approval,
        }
    # Agentes personalizados: se definen en el Edificio Cognitivo con su propio prompt.
    try:
        path = Path(__file__).resolve().parent.parent / "config" / "cognitive_building.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        for floor in data.get("floors", []):
            for office in floor.get("agents", []):
                if office.get("agent_id") == agent_id:
                    return {
                        "agent_id": agent_id,
                        "name": office.get("display_name") or agent_id.replace("_", " ").title(),
                        "office": office.get("office") or "Oficina",
                        "responsibility": office.get("responsibility") or office.get("prompt") or "",
                        "approval": office.get("approval") or "Sin aprobación requerida.",
                    }
    except Exception:
        pass
    return {"agent_id": agent_id, "name": agent_id.replace("_", " ").title(), "office": "Oficina", "responsibility": "", "approval": ""}


def _load_activity() -> dict:
    try:
        data = json.loads(_ACTIVITY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save_activity(data: dict) -> None:
    _ACTIVITY_FILE.parent.mkdir(parents=True, exist_ok=True)
    _ACTIVITY_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def activity_snapshot() -> dict:
    """Estado operativo persistido de cada oficina (trabajando/durmiendo)."""
    data=_load_activity()
    with _REQUEST_LOCK:
        for agent_id,entry in data.items():
            if entry.get('state')=='working' and agent_id not in _ACTIVE_REQUESTS:
                entry['persisted_state']='working'
                entry['state']='sleeping'
                entry['execution_verified']=False
            else:entry['execution_verified']=agent_id in _ACTIVE_REQUESTS
    return data


def begin_request(agent_id):
    with _REQUEST_LOCK:_ACTIVE_REQUESTS.add(agent_id)


def finish_request(agent_id,outcome='RESPONDED'):
    with _REQUEST_LOCK:
        _ACTIVE_REQUESTS.discard(agent_id)
        data=_load_activity();entry=data.get(agent_id,{})
        task=entry.get('task') or {}
        task.update(status=outcome,updated_at=_now())
        _set_activity(agent_id,'sleeping',task,_now())
    _write_index()


@_synchronized
def _set_activity(agent_id: str, state: str, task: dict | None, last_activity: str) -> dict:
    data = _load_activity()
    entry = data.setdefault(agent_id, {})
    entry["state"] = state
    if task is not None:
        entry["task"] = task
    entry["last_activity"] = last_activity
    _save_activity(data)
    return {"agent_id": agent_id, "state": state, "task": entry.get("task"), "last_activity": last_activity}


def assign_task(agent_id: str, message: str, author: str = "Usuario") -> dict:
    """Despierta al agente, registra el encargo y documenta el inicio en Obsidian."""
    meta = _agent_meta(agent_id)
    now = _now()
    subject = _slug(message)
    task = {
        "subject": subject,
        "status": "IN_PROGRESS",
        "assigned_at": now,
        "updated_at": now,
    }
    activity = _set_activity(agent_id, "working", task, now)
    _write_thread(agent_id, meta["name"], author, message, {"estado": "IN_PROGRESS"})
    activity["agent"] = meta
    return activity


@_synchronized
def complete_task(agent_id: str) -> dict:
    """Marca la tarea como completada; el agente vuelve a dormir y se documenta."""
    meta = _agent_meta(agent_id)
    now = _now()
    data = _load_activity()
    entry = data.get(agent_id, {})
    task = entry.get("task") or {}
    task["status"] = "COMPLETED"
    task["updated_at"] = now
    activity = _set_activity(agent_id, "sleeping", task, now)
    _write_thread(agent_id, meta["name"], meta["name"], "_Tarea completada por el usuario._", {"estado": "COMPLETED"})
    _write_index()
    activity["agent"] = meta
    return activity


@_synchronized
def append_message(agent_id: str, author: str, text: str, extra: dict | None = None) -> None:
    """Agrega un mensaje al hilo del día y refresca la última actividad."""
    meta = _agent_meta(agent_id)
    _write_thread(agent_id, meta["name"], author, text, extra)
    data = _load_activity()
    entry = data.get(agent_id)
    if entry:
        entry["last_activity"] = _now()
        _save_activity(data)


@_synchronized
def _write_thread(agent_id: str, display_name: str, author: str, text: str, extra: dict | None = None) -> Path:
    agents_dir = _agents_dir()
    meta = _agent_meta(agent_id)
    path = agents_dir / "Conversaciones" / f"{agent_id}_{_today()}.md"
    frontmatter = {
        "agente": agent_id,
        "oficina": meta["office"],
        "proyecto": "CYRA",
        "estado": (extra or {}).get("estado", "IN_PROGRESS"),
        "fecha": _now(),
    }
    if path.exists():
        body = path.read_text(encoding="utf-8", errors="replace")
        block = f"\n## {author}\n\n{text}\n"
        path.write_text(body.rstrip() + "\n" + block, encoding="utf-8")
    else:
        head = "---\n"
        for key in _FRONTMATTER_FIELDS:
            value = frontmatter.get(key, "")
            head += f"{key}: {value}\n"
        head += "---\n\n# Encargo a " + display_name + "\n\n"
        body = f"## {author}\n\n{text}\n"
        path.write_text(head + body, encoding="utf-8")
    return path


@_synchronized
def conversation(agent_id: str, limit: int = 30) -> list[dict]:
    """Read bounded history across days, retaining original provenance."""
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',str(agent_id)):raise ValueError('Agente inválido.')
    limit=max(1,min(200,int(limit)))
    folder=_agents_dir()/'Conversaciones'
    paths=sorted(folder.glob(f'{agent_id}_*.md'),reverse=True)[:30]
    messages=[]
    for path in reversed(paths):
        if path.is_symlink() or path.stat().st_size>2000000:continue
        text=path.read_text(encoding='utf8',errors='replace')
        current=None
        for line in text.splitlines():
            match=re.match(r'^## (.+)$',line.strip())
            if match:
                if current and current['text']:messages.append(current)
                current={'author':match[1],'text':'','ts':path.stem.rsplit('_',1)[-1],'source':str(path)}
            elif current is not None and line.strip():current['text']+=('\n' if current['text'] else '')+line.strip()
        if current and current['text']:messages.append(current)
    return messages[-limit:]


def thread_path(agent_id: str) -> str:
    """Ruta absoluta del hilo de conversación actual del agente."""
    agents_dir = _agents_dir()
    candidates = sorted(
        (agents_dir / "Conversaciones").glob(f"{agent_id}_*.md"),
        reverse=True,
    )
    return str(candidates[0]) if candidates else str(agents_dir / "Conversaciones" / f"{agent_id}_{_today()}.md")


@_synchronized
def _write_index() -> None:
    """Regenera CYRA_Agents/Actividad.md con el estado de todas las oficinas."""
    agents_dir = _agents_dir()
    data = activity_snapshot()
    lines = [
        "---",
        "tipo: DASHBOARD-AGENTES",
        "modulo: CYRA",
        "fecha: " + _now(),
        "estado: VIVO",
        "tags: [cyra, agentes, edificio-cognitivo]",
        "---",
        "",
        "# Actividad del Edificio Cognitivo",
        "",
        "| Agente | Oficina | Estado | Tarea actual | Última actividad |",
        "| --- | --- | --- | --- | --- |",
    ]
    agents_dir = Path(str(agents_dir))
    for agent_id, entry in sorted(data.items()):
        meta = _agent_meta(agent_id)
        estado = "EN SOLICITUD" if entry.get("state") == "working" else "SIN EJECUCIÓN VERIFICADA"
        task = (entry.get("task") or {}).get("subject", "—")
        if (agents_dir / f"{agent_id}.md").exists():
            agent_ref = f"[[{agent_id}]]"
        elif (agents_dir / "Conversaciones" / f"{agent_id}.md").exists():
            agent_ref = f"[[Conversaciones/{agent_id}|{agent_id}]]"
        else:
            agent_ref = f"`{agent_id}`"
        lines.append(f"| {agent_ref} | {meta['office']} | {estado} | {task} | {entry.get('last_activity', '—')} |")
    if not data:
        lines.append("| — | — | DURMIENDO | Sin encargos registrados | — |")
    lines.append("")
    lines.append("_Documentado automáticamente por CYRA. Las conversaciones completas viven en `CYRA_Agents/Conversaciones/`._")
    (agents_dir / "Actividad.md").write_text("\n".join(lines), encoding="utf-8")