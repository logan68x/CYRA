"""Automatizaciones personales activadas por frases del usuario."""
from __future__ import annotations

import json
import threading
import uuid
import webbrowser
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
RULES_PATH = BASE_DIR / "config" / "rules.json"
_LOCK = threading.RLock()


def _load_rules() -> list[dict]:
    with _LOCK:
        try:
            value = json.loads(RULES_PATH.read_text(encoding="utf-8"))
            return value if isinstance(value, list) else []
        except Exception:
            return []


def _save_rules(rules: list[dict]) -> None:
    with _LOCK:
        RULES_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary = RULES_PATH.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(rules, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(RULES_PATH)


def _public_rule(rule: dict) -> dict:
    return {
        "id": rule.get("id"), "name": rule.get("name"),
        "enabled": rule.get("enabled", True), "condition": rule.get("condition", {}),
        "action": rule.get("action", {}),
    }


def rules_engine(parameters: dict, player=None) -> str:
    operation = str(parameters.get("action") or "list").lower().strip()
    rules = _load_rules()

    if operation in {"list", "list_phrases"}:
        selected = [rule for rule in rules if operation == "list" or (rule.get("condition") or {}).get("type") == "phrase"]
        return "Automatizaciones registradas:\n" + json.dumps([_public_rule(rule) for rule in selected], ensure_ascii=False, indent=2)

    if operation == "create":
        condition = parameters.get("condition") if isinstance(parameters.get("condition"), dict) else {}
        action_def = parameters.get("action_def") if isinstance(parameters.get("action_def"), dict) else {}
        trigger = str(condition.get("trigger") or parameters.get("phrase") or "").strip()
        if str(condition.get("type") or "phrase") != "phrase" or not trigger:
            return "Por ahora los comandos personalizados requieren condition={type:'phrase', trigger:'frase'})."
        if not action_def.get("type"):
            return "Falta action_def con una acción existente o una secuencia composite."
        rule = {
            "id": uuid.uuid4().hex[:12],
            "name": str(parameters.get("name") or trigger)[:100],
            "enabled": True,
            "condition": {"type": "phrase", "trigger": trigger, "match": str(condition.get("match") or "contains")},
            "phrase": trigger,
            "action": action_def,
        }
        rules.append(rule)
        _save_rules(rules)
        return f"Comando personalizado '{rule['name']}' creado para la frase '{trigger}'."

    rule_id = str(parameters.get("rule_id") or "").strip()
    index = next((i for i, rule in enumerate(rules) if str(rule.get("id")) == rule_id), -1)
    if index < 0:
        return "No se encontró la automatización indicada."
    if operation == "delete":
        removed = rules.pop(index)
        _save_rules(rules)
        return f"Automatización '{removed.get('name')}' eliminada."
    if operation in {"enable", "disable"}:
        rules[index]["enabled"] = operation == "enable"
        _save_rules(rules)
        return f"Automatización {'habilitada' if operation == 'enable' else 'deshabilitada'}."
    if operation == "trigger":
        result = _run_action(rules[index].get("action") or {}, player)
        return f"Automatización ejecutada: {result}"
    return f"Operación '{operation}' no admitida."


def start_rules_runner(player=None, speak=None) -> None:
    """Reservado para reglas horarias; las frases se evalúan en el canal activo."""
    return None


def check_phrase_triggers(text: str) -> list[dict]:
    normalized = str(text or "").casefold().strip()
    triggered = []
    for rule in _load_rules():
        if not rule.get("enabled", True):
            continue
        condition = rule.get("condition") if isinstance(rule.get("condition"), dict) else {}
        phrase = str(condition.get("trigger") or rule.get("phrase") or "").casefold().strip()
        match = str(condition.get("match") or "contains").lower()
        matched = normalized == phrase if match == "exact" else normalized.startswith(phrase) if match == "startswith" else phrase in normalized
        if phrase and matched:
            triggered.append(rule)
    return triggered


def _run_action(action: dict, player=None) -> str:
    kind = str(action.get("type") or "").lower().strip()
    try:
        if kind == "composite":
            actions = action.get("actions") if isinstance(action.get("actions"), list) else []
            return " | ".join(_run_action(item, player) for item in actions[:12] if isinstance(item, dict))
        if kind == "open_app":
            from actions.open_app import open_app
            return open_app({"app_name": action.get("app_name") or action.get("name")}, player=player)
        if kind == "spotify_play":
            from actions.spotify_control import spotify_control
            return spotify_control({"action": "play", "query": action.get("query", "")}, player=player)
        if kind == "browser":
            url = str(action.get("url") or "").strip()
            if not url.startswith(("http://", "https://")):
                return "URL bloqueada: debe comenzar con http:// o https://."
            webbrowser.open(url)
            return f"Navegador abierto en {url}."
        if kind == "smart_home":
            from actions.smart_home import smart_home
            return smart_home(action, player=player)
        if kind in {"notify", "speak"}:
            message = str(action.get("message") or "Automatización ejecutada.")[:1000]
            if player and hasattr(player, "write_log"):
                player.write_log(message)
            return message
        if kind == "run_script":
            return "La ejecución libre de scripts requiere revisión manual y no está permitida desde un comando de voz."
        return f"Tipo de acción no reconocido: {kind or 'vacío'}."
    except Exception as exc:
        return f"No se pudo ejecutar la acción {kind}: {exc}"
