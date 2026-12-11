"""Herramienta pública del equipo empresarial de agentes de CYRA."""
from __future__ import annotations

from agent.company_orchestrator import build_instagram_campaign_plan, company_status, execute_instagram_campaign, plan_instagram_workflow
from agent.cybersecurity_team import cybersecurity_status, prepare_cybersecurity_work


def company_agents(parameters: dict, player=None):
    action = str(parameters.get("action", "status")).lower().strip().replace("plan/campaign", "campaign").replace("campaign/plan", "campaign")
    if action in {'activity','actividad'}:
        from core.agent_activity_status import snapshot,format_activity
        data=snapshot();return {'ok':True,'activity':data,'summary':format_activity(data)}
    if action in {'coordinate','dirigir','investigate'}:
        from core.agent_direction import AgentDirection
        return AgentDirection().run_research(str(parameters.get('brief') or parameters.get('text') or ''))
    if action in {"status", "list", "agents", "tools"}:
        return company_status()
    if action in {"launch", "execute", "produce", "full_campaign"}:
        result = execute_instagram_campaign(
            str(parameters.get("brief") or parameters.get("text") or ""),
            str(parameters.get("account") or "@cyra.borg"),
            int(parameters.get("days", 30) or 30),
            int(parameters.get("count", 3) or 3),
        )
        if isinstance(result, dict) and result.get("calendar"):
            from actions.social_media import persist_campaign_plan
            result["persistence"] = persist_campaign_plan(result, result.get("hermes"))
        return result
    if action in {"plan", "campaign", "instagram", "reels"}:
        if action in {"campaign", "instagram"} or parameters.get("deliverable"):
            result = build_instagram_campaign_plan(
                str(parameters.get("brief") or parameters.get("text") or ""),
                str(parameters.get("account") or "@cyra.borg"),
                int(parameters.get("days", 30) or 30),
            )
            if isinstance(result, dict) and result.get("calendar"):
                from actions.social_media import persist_campaign_plan
                result["persistence"] = persist_campaign_plan(result, result.get("hermes"))
            return result
        kind = "reels" if action == "reels" or str(parameters.get("content_kind", "")).lower() == "reels" else "campaign"
        return plan_instagram_workflow(
            str(parameters.get("brief") or parameters.get("text") or ""),
            kind,
            int(parameters.get("count", 3) or 3),
        )
    if action in {"cybersecurity", "security", "cyber", "cyber_status"}:
        return cybersecurity_status()
    if action in {"cyber_plan", "security_plan"}:
        return prepare_cybersecurity_work(
            str(parameters.get("agent_id") or "security_director"),
            str(parameters.get("brief") or parameters.get("text") or ""),
        )
    return {"ok": False, "error": f"Acción de empresa no reconocida: {action}"}


def format_campaign_plan(plan: dict) -> str:
    if not isinstance(plan, dict) or not plan.get("ok"):
        return str((plan or {}).get("error") or "No se pudo crear el plan de campaña.")
    strategy = plan.get("strategy", {})
    lines = [
        f"Plan de campaña preparado para {plan.get('account', '@cyra.borg')} (modo borrador).",
        f"Objetivo: {strategy.get('objective', '')}",
        "",
        "Primera semana:",
    ]
    for item in plan.get("first_week", []):
        lines.extend([
            f"Día {item.get('day')} · {item.get('format')} · {item.get('topic')}",
            f"Inicio: {item.get('hook')}",
            f"CTA: {item.get('cta')}",
            "",
        ])
    produced = int(plan.get("produced_count", 0) or 0)
    if plan.get("production") is not None:
        lines.append(f"Producción local: {produced} pieza(s) generada(s) con ComfyUI y guardada(s) como borrador.")
        lines.append("Hermes participó en estrategia." if plan.get("hermes", {}).get("used") else "Hermes no respondió; CYRA continuó con el equipo local.")
    lines.append(str(plan.get("next_action") or "Calendario completo generado. Revisar antes de publicar."))
    return "\n".join(lines).strip()
