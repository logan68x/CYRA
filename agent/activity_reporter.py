"""Reporter de Actividades CYRA - Registro y Reporte.

Responsabilidades:
- Registrar todas las respuestas realizadas por CYRA
- Generar reportes de actividad por chat/usuario/grupo
- Coordinar con agentes Hermes para reporte de actividades
- Mantener historial de interacciones para auditoría
- Proporcionar estadísticas de uso y frecuencia

Reportes guardados en: <Vault>/CYRA_Agents/Reports/
Integración con Hermes para actividad en tiempo real
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent.company_orchestrator import AGENTS

_AGENTS_BY_ID = {agent.agent_id: agent for agent in AGENTS}


def _get_vault_dir() -> Path:
    """Obtener directorio del Vault de Obsidian."""
    try:
        from actions.obsidian_brain import get_vault_dir
        return Path(str(get_vault_dir()))
    except Exception:
        return Path.home() / "ObsidianVault"


def _reports_dir() -> Path:
    """Directorio para reportes de actividad."""
    path = _get_vault_dir() / "CYRA_Agents" / "Reports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


_NOW = lambda: datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


_activities: List[Dict[str, Any]] = []


def log_activity(
    agent_id: str,
    action: str,
    target: str,
    details: str = "",
    success: bool = True,
) -> str:
    """Registrar una actividad de CYRA."""
    global _activities
    entry = {
        "id": hash(f"{_NOW()}{agent_id}{action}{target}") % 1000000,
        "timestamp": _NOW(),
        "agent_id": agent_id,
        "action": action,
        "target": target,
        "details": details,
        "success": success,
    }
    
    _activities.append(entry)
    
    # Mantener límite de actividades registradas
    max_activities = 500
    if len(_activities) > max_activities:
        _activities = _activities[-max_activities:]
    
    # Guardar automáticamente en archivo
    _save_activity(entry)
    
    # Coordinar con Hermes si está disponible
    try:
        _coordinate_with_hermes(entry)
    except Exception:
        pass
    
    return entry["id"]


def _save_activity(entry: Dict[str, Any]) -> None:
    """Guardar actividad en archivo local."""
    reports_path = _reports_dir()
    report_file = reports_path / f"activity_{_today()}.jsonl"
    
    try:
        with open(report_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _coordinate_with_hermes(entry: Dict[str, Any]) -> None:
    """Coordena con agente Hermes para reporte de actividad."""
    try:
        from agent.office_chat import _agent_meta, _ACTIVITY_FILE
        # Enviar reporte simplificado a Hermes gateway
        # Esto se activaría si Hermes está en línea
        pass
    except Exception:
        pass


def _stored_activities():
    """Reload persisted receipts after restart; retain bounded recent history."""
    rows=[]
    for path in sorted(_reports_dir().glob('activity_*.jsonl'))[-90:]:
        if path.is_symlink() or path.stat().st_size>5000000:continue
        for line in path.read_text(encoding='utf8',errors='replace').splitlines():
            try:
                row=json.loads(line)
                if isinstance(row,dict):rows.append(row)
            except ValueError:continue
    seen={(r.get('id'),r.get('timestamp')) for r in rows}
    rows.extend(r for r in _activities if (r.get('id'),r.get('timestamp')) not in seen)
    return sorted(rows,key=lambda r:str(r.get('timestamp','')))[-10000:]

def get_recent_activities(
    last_n: int = 20,
    agent_filter: Optional[str] = None,
    action_filter: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Obtener actividades recientes filtradas."""
    activities = _stored_activities()
    
    if agent_filter:
        activities = [a for a in activities if a.get("agent_id") == agent_filter]
    
    if action_filter:
        activities = [a for a in activities if a.get("action") == action_filter]
    
    return activities[-max(1,int(last_n)):]


def get_activity_statistics(
    days: int = 30,
    action_type: Optional[str] = None,
    agent_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """Generar estadísticas de actividad para los últimos N días."""
    from datetime import datetime, timedelta
    
    since_date = datetime.now() - timedelta(days=days)
    relevant = []
    
    for entry in _stored_activities():
        try:
            entry_date = datetime.strptime(entry.get("timestamp", ""), "%Y-%m-%dT%H:%M:%S")
            if entry_date >= since_date:
                if (not action_type or entry.get("action") == action_type) and (not agent_filter or entry.get("agent_id")==agent_filter):
                    relevant.append(entry)
        except Exception:
            continue
    
    # Contar por acción
    action_counts: Dict[str, int] = {}
    for entry in relevant:
        action = entry.get("action", "unknown")
        action_counts[action] = action_counts.get(action, 0) + 1
    
    # Contar por éxito
    success_count = sum(1 for e in relevant if e.get("success", False))
    total = len(relevant)
    
    return {
        "period_days": days,
        "total_activities": total,
        "successful_activities": success_count,
        "failed_activities": total - success_count,
        "action_breakdown": action_counts,
        "success_rate": round((success_count / total * 100) if total > 0 else 0, 2),
    }


def export_activity_report(
    format_type: str = "json",
    days: int = 30,
    agent_filter: Optional[str] = None,
) -> str:
    """Exportar reporte de actividad formateado."""
    stats = get_activity_statistics(days=days, agent_filter=agent_filter)
    
    if format_type == "json":
        return json.dumps(stats, ensure_ascii=False, indent=2)
    elif format_type == "summary":
        lines = [
            f"Reporte de Actividad CYRA - Últimos {days} días",
            "=" * 50,
            f"Total de actividades: {stats['total_activities']}",
            f"Éxitos: {stats['successful_activities']}",
            f"Fallos: {stats['failed_activities']}",
            f"Tasa de éxito: {stats['success_rate']}%",
            "",
            "Desglose por acción:",
        ]
        for action, count in stats.get("action_breakdown", {}).items():
            lines.append(f"  - {action}: {count}")
        lines.append("")
        lines.append(f"Última actualización: {_NOW()}")
        return "\n".join(lines)
    
    return json.dumps(stats, ensure_ascii=False)