"""goals.py — Clean dynamic goals/tasks tracker."""
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
GOALS_PATH = BASE_DIR / "config" / "goals.json"

def goals(parameters: dict, player=None) -> str:
    """Read, create, or update user goals and benchmarks."""
    action = parameters.get("action", "list").lower()
    
    if action == "list":
        if not GOALS_PATH.exists():
            return "No tienes metas activas definidas."
        try:
            items = json.loads(GOALS_PATH.read_text(encoding="utf-8"))
            return "Metas activas:\n" + "\n".join(f"- {g}" for g in items)
        except Exception:
            return "No se encontraron metas activas."
            
    elif action == "add":
        goal_text = parameters.get("goal", "").strip()
        if not goal_text:
            return "Necesito el texto de la meta para registrarla."
        try:
            items = []
            if GOALS_PATH.exists():
                items = json.loads(GOALS_PATH.read_text(encoding="utf-8"))
            items.append(goal_text)
            GOALS_PATH.parent.mkdir(parents=True, exist_ok=True)
            GOALS_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")
            try:
                from memory.deep_memory import get_deep_memory
                dm = get_deep_memory()
                dm.add_or_reconcile_fact("wishes", f"goal_{len(items)}", goal_text, source="goals_tool")
                dm.link_relation("default", "has_goal", goal_text, source="goals_tool")
            except Exception:
                pass
            return f"Meta '{goal_text}' registrada correctamente."
        except Exception as e:
            return f"No se pudo registrar la meta: {e}"
            
    return f"Goal action '{action}' is not supported yet."
