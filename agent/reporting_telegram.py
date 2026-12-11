"""
reporting_telegram.py — Sistema de Informes Activable por Telegram.

CYRA genera y envía informes automáticos a los chats de Telegram autorizados.

Tipos disponibles:
- daily_cartera:   Resumen diario de cartera (saldo, posiciones, plan del día).
- daily_rendimiento: Rendimiento del día vs día anterior.
- weekly_summary:    Informe semanal con tendencias y comparativa.
- monthly_summary:   Informe mensual completo.
- alerts:            Alertas inmediatas (operaciones ejecutadas, fallos).

Frecuencia configurable por el usuario vía comandos Telegram.

Persistencia en CYRA_Agents/Reports/subscriptions.json y reports.jsonl.

Uso:
    from agent.reporting_telegram import (
        subscribe_chat, unsubscribe_chat, generate_report,
        send_report_to_chat, list_subscriptions,
    )

    # Suscribir el chat actual a informes diarios
    subscribe_chat(chat_id=12345, chat_name="Familia", report_type="daily_cartera", hour=8)

    # Generar y enviar informe
    send_report_to_chat(chat_id=12345, report_type="daily_cartera")
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, List, Optional

_LOG = logging.getLogger("cyra.reporting_telegram")

_SUBSCRIPTIONS_FILE = "subscriptions.json"
_REPORTS_FILE = "reports.jsonl"


def _vault_dir() -> Path:
    """Devuelve directorio del Vault para almacenar suscripciones e informes."""
    try:
        from actions.obsidian_brain import get_vault_dir
        base = Path(str(get_vault_dir()))
    except Exception:
        base = Path.home() / "ObsidianVault"
    p = base / "CYRA_Agents" / "Reports"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ============================================================
# Modelos
# ============================================================

@dataclass
class ReportSubscription:
    """Suscripción de un chat a un tipo de informe."""
    sub_id: str = ""
    chat_id: int = 0
    chat_name: str = ""
    report_type: str = "daily_cartera"  # daily_cartera, daily_rendimiento, weekly_summary, monthly_summary, alerts
    frequency: str = "daily"             # daily | weekly | monthly | on_demand
    hour: int = 9
    minute: int = 0
    day_of_week: int = 0  # 0=lunes, 6=domingo (sólo weekly)
    day_of_month: int = 1  # 1-31 (sólo monthly)
    enabled: bool = True
    created_at: float = 0.0
    last_sent_at: Optional[float] = None
    last_status: str = ""  # success/failed/none

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GeneratedReport:
    """Informe generado."""
    report_id: str = ""
    timestamp: float = 0.0
    report_type: str = ""
    chat_id: int = 0
    content: str = ""
    success: bool = True
    error: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# ============================================================
# Tipos de Informe — Generación
# ============================================================

def generate_report(report_type: str = "daily_cartera") -> dict:
    """Genera el contenido de un informe del tipo especificado."""
    if report_type == "daily_cartera":
        return _gen_daily_cartera()
    elif report_type == "daily_rendimiento":
        return _gen_daily_rendimiento()
    elif report_type == "weekly_summary":
        return _gen_weekly_summary()
    elif report_type == "monthly_summary":
        return _gen_monthly_summary()
    elif report_type == "alerts":
        return _gen_alerts()
    elif report_type == "trading_plan":
        return _gen_trading_plan_summary()
    else:
        return {"content": f"Tipo de informe desconocido: {report_type}",
                "success": False, "error": "unknown_type"}


def _gen_daily_cartera() -> dict:
    """Informe diario de cartera: saldo, posiciones, plan del día."""
    try:
        from actions.cocos_trading import portfolio_status
        snap = portfolio_status()
    except Exception as e:
        return {"content": f"❌ No pude leer tu cartera en Cocos: {e}",
                "success": False, "error": str(e)}

    lines = [
        f"📊 *Informe diario de cartera* — {datetime.now().strftime('%d/%m/%Y')}",
        "",
        f"💰 Saldo ARS: ${snap.get('available_cash_ars', 0):,.2f}",
        f"💰 Saldo USD: USD {snap.get('available_cash_usd', 0):,.2f}",
        f"📈 Posiciones: {len(snap.get('positions', []))}",
        "",
    ]

    positions = snap.get("positions", [])
    if positions:
        lines.append("*Posiciones:*")
        for p in positions[:10]:
            sym = p.get("symbol", "?")
            qty = p.get("quantity", 0)
            px = p.get("current_price", 0)
            lines.append(f"  • {sym}: {qty:g} @ ${px:,.2f}")
    else:
        lines.append("_Sin posiciones registradas._")

    lines.append("")
    lines.append("💡 Tip: pedí `/plan diario` para recibir recomendaciones de hoy.")

    return {"content": "\n".join(lines), "success": True, "error": ""}


def _gen_daily_rendimiento() -> dict:
    """Comparativa rendimiento vs día anterior (estimado)."""
    try:
        from actions.cocos_trading import trading_history
        trades = trading_history(days=1)
    except Exception:
        trades = []

    lines = [
        f"📈 *Rendimiento del día* — {datetime.now().strftime('%d/%m/%Y')}",
        "",
    ]
    if not trades:
        lines.append("_Sin operaciones registradas hoy._")
    else:
        executed = [t for t in trades if t.get("status") in {"EXECUTED", "DRY_RUN"}]
        failed = [t for t in trades if t.get("status") == "FAILED"]
        lines.append(f"✅ Operaciones ejecutadas: {len(executed)}")
        lines.append(f"❌ Operaciones fallidas: {len(failed)}")
        lines.append("")
        for t in trades[:5]:
            side = t.get("side", "?").upper()
            sym = t.get("symbol", "?")
            amt = t.get("total_amount", 0)
            st = t.get("status", "?")
            lines.append(f"  • {side} {sym} — ${amt:,.2f} — {st}")
    return {"content": "\n".join(lines), "success": True, "error": ""}


def _gen_weekly_summary() -> dict:
    """Resumen semanal: trades, balance, top performers."""
    try:
        from actions.cocos_trading import trading_history
        trades = trading_history(days=7)
    except Exception:
        trades = []

    lines = [
        f"📅 *Resumen semanal* — {datetime.now().strftime('%d/%m/%Y')}",
        "",
    ]
    if not trades:
        lines.append("_Sin operaciones registradas esta semana._")
    else:
        buys = [t for t in trades if t.get("side") == "buy"]
        sells = [t for t in trades if t.get("side") == "sell"]
        total_invest = sum(t.get("total_amount", 0) for t in buys)
        total_divest = sum(t.get("total_amount", 0) for t in sells)

        lines.append(f"📊 Operaciones esta semana: {len(trades)}")
        lines.append(f"🟢 Compras: {len(buys)} — ${total_invest:,.2f}")
        lines.append(f"🔴 Ventas: {len(sells)} — ${total_divest:,.2f}")
        lines.append("")
        # Top 3 operadoes por monto
        sorted_trades = sorted(trades, key=lambda t: t.get("total_amount", 0), reverse=True)
        lines.append("*Operaciones más grandes:*")
        for t in sorted_trades[:3]:
            sym = t.get("symbol", "?")
            amt = t.get("total_amount", 0)
            side = t.get("side", "?").upper()
            lines.append(f"  • {side} {sym} — ${amt:,.2f}")
    return {"content": "\n".join(lines), "success": True, "error": ""}


def _gen_monthly_summary() -> dict:
    """Resumen mensual."""
    try:
        from actions.cocos_trading import trading_history
        trades = trading_history(days=30)
    except Exception:
        trades = []

    lines = [
        f"📆 *Resumen mensual* — {datetime.now().strftime('%d/%m/%Y')}",
        "",
    ]
    if not trades:
        lines.append("_Sin operaciones registradas este mes._")
    else:
        total = len(trades)
        buys = sum(1 for t in trades if t.get("side") == "buy")
        sells = sum(1 for t in trades if t.get("side") == "sell")
        total_ars = sum(t.get("total_amount", 0) for t in trades)

        lines.append(f"📊 Total operaciones: {total}")
        lines.append(f"🟢 Compras: {buys}")
        lines.append(f"🔴 Ventas: {sells}")
        lines.append(f"💵 Volumen total: ${total_ars:,.2f} ARS")
    return {"content": "\n".join(lines), "success": True, "error": ""}


def _gen_alerts() -> dict:
    """Alertas recientes (última operación)."""
    try:
        from actions.cocos_trading import trading_history
        trades = trading_history(days=1)
    except Exception:
        trades = []

    if not trades:
        return {"content": "🟢 Sin alertas. Sin operaciones en las últimas 24h.", "success": True}

    lines = ["⚠️ *Alertas recientes:*", ""]
    for t in trades[-5:]:
        side = t.get("side", "?").upper()
        sym = t.get("symbol", "?")
        st = t.get("status", "?")
        amt = t.get("total_amount", 0)
        emoji = "✅" if st == "EXECUTED" else ("❌" if st == "FAILED" else "⏳")
        lines.append(f"{emoji} {side} {sym} — ${amt:,.2f} — {st}")
    return {"content": "\n".join(lines), "success": True, "error": ""}


def _gen_trading_plan_summary() -> dict:
    """Resumen del plan diario si existe."""
    try:
        from agent.daily_trading_plan import get_today_plan
        plan_dict = get_today_plan()
        if not plan_dict:
            return {"content": "📋 No hay plan diario para hoy. Pedí `/plan diario`.",
                    "success": True}
        lines = [
            f"📋 *Plan diario — {plan_dict.get('date', 'hoy')}*",
            "",
            f"🎯 Operaciones: {len(plan_dict.get('operations', []))}",
            f"💵 Inversión: ${plan_dict.get('total_invest_ars', 0):,.2f} ARS + "
            f"USD {plan_dict.get('total_invest_usd', 0):,.2f}",
            f"📈 Yield diario estimado: ~${plan_dict.get('estimated_daily_yield_ars', 0):,.2f}",
            f"📌 Estado: {plan_dict.get('state', '?')}",
            "",
            "Respondé `/plan aprobar` o `/plan rechazar`.",
        ]
        return {"content": "\n".join(lines), "success": True}
    except Exception as e:
        return {"content": f"❌ Error generando resumen de plan: {e}",
                "success": False, "error": str(e)}


# ============================================================
# Suscripciones (persistencia)
# ============================================================

def _load_subscriptions() -> List[ReportSubscription]:
    p = _vault_dir() / _SUBSCRIPTIONS_FILE
    if not p.exists():
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.loads(f.read())
        return [ReportSubscription(**s) for s in data]
    except Exception:
        return []


def _save_subscriptions(subs: List[ReportSubscription]) -> None:
    p = _vault_dir() / _SUBSCRIPTIONS_FILE
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump([s.to_dict() for s in subs], f, ensure_ascii=False, indent=2)
    except Exception as e:
        _LOG.error(f"No pude guardar suscripciones: {e}")


def subscribe_chat(chat_id: int, chat_name: str = "",
                   report_type: str = "daily_cartera",
                   frequency: str = "daily",
                   hour: int = 9, minute: int = 0,
                   day_of_week: int = 0,
                   day_of_month: int = 1) -> dict:
    """Suscribe un chat a informes automáticos."""
    valid_types = {"daily_cartera", "daily_rendimiento", "weekly_summary",
                   "monthly_summary", "alerts", "trading_plan"}
    if report_type not in valid_types:
        return {"ok": False, "error": f"Tipo '{report_type}' inválido. Use: {', '.join(valid_types)}"}
    valid_freq = {"daily", "weekly", "monthly", "on_demand"}
    if frequency not in valid_freq:
        return {"ok": False, "error": f"Frecuencia '{frequency}' inválida. Use: {', '.join(valid_freq)}"}

    subs = _load_subscriptions()
    # Reemplazar si ya existe para este chat + tipo
    subs = [s for s in subs if not (s.chat_id == chat_id and s.report_type == report_type)]

    sub = ReportSubscription(
        sub_id=f"sub_{chat_id}_{report_type}_{int(time.time())}",
        chat_id=chat_id,
        chat_name=chat_name,
        report_type=report_type,
        frequency=frequency,
        hour=hour,
        minute=minute,
        day_of_week=day_of_week,
        day_of_month=day_of_month,
        enabled=True,
        created_at=time.time(),
    )
    subs.append(sub)
    _save_subscriptions(subs)
    return {"ok": True, "subscription": sub.to_dict()}


def unsubscribe_chat(chat_id: int, report_type: Optional[str] = None) -> dict:
    """Cancela suscripciones de un chat (todas si report_type es None)."""
    subs = _load_subscriptions()
    before = len(subs)
    if report_type:
        subs = [s for s in subs if not (s.chat_id == chat_id and s.report_type == report_type)]
    else:
        subs = [s for s in subs if s.chat_id != chat_id]
    removed = before - len(subs)
    _save_subscriptions(subs)
    return {"ok": True, "removed": removed}


def list_subscriptions(chat_id: Optional[int] = None) -> List[dict]:
    """Lista suscripciones (todas o de un chat específico)."""
    subs = _load_subscriptions()
    if chat_id is not None:
        subs = [s for s in subs if s.chat_id == chat_id]
    return [s.to_dict() for s in subs]


def set_subscription_enabled(sub_id: str, enabled: bool) -> bool:
    """Activa o desactiva una suscripción."""
    subs = _load_subscriptions()
    found = False
    for s in subs:
        if s.sub_id == sub_id:
            s.enabled = enabled
            found = True
            break
    if found:
        _save_subscriptions(subs)
    return found


# ============================================================
# Envío de Informes
# ============================================================

def send_report_to_chat(chat_id: int, report_type: str,
                          telegram_send_func=None) -> bool:
    """Genera un informe y lo envía a un chat (función inline usada por el bot)."""
    report_data = generate_report(report_type)
    report = GeneratedReport(
        report_id=f"rep_{int(time.time())}_{chat_id}",
        timestamp=time.time(),
        report_type=report_type,
        chat_id=chat_id,
        content=report_data["content"],
        success=report_data.get("success", True),
        error=report_data.get("error", ""),
    )
    _persist_report(report)
    if telegram_send_func and report.success:
        try:
            telegram_send_func(chat_id, report.content)
            return True
        except Exception as e:
            _LOG.error(f"Error enviando informe a {chat_id}: {e}")
            report.error = str(e)
            _persist_report(report)
            return False
    return False


def _persist_report(report: GeneratedReport) -> None:
    p = _vault_dir() / _REPORTS_FILE
    try:
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(report.to_dict(), ensure_ascii=False) + "\n")
    except Exception as e:
        _LOG.error(f"No pude guardar reporte: {e}")


# ============================================================
# Worker — Envío según suscripciones
# ============================================================

def get_due_subscriptions(now: Optional[datetime] = None) -> List[dict]:
    """Devuelve suscripciones que deben enviar un informe ahora."""
    now = now or datetime.now()
    subs = _load_subscriptions()
    due = []
    for s in subs:
        if not s.enabled:
            continue
        if s.frequency == "on_demand":
            continue
        # Verificar hora
        if s.hour != now.hour or s.minute != now.minute:
            continue
        # Verificar día según frecuencia
        if s.frequency == "weekly" and s.day_of_week != now.weekday():
            continue
        if s.frequency == "monthly" and s.day_of_month != now.day:
            continue
        # Evitar envíos duplicados el mismo día
        if s.last_sent_at:
            last = datetime.fromtimestamp(s.last_sent_at)
            if last.date() >= now.date():
                continue
        due.append(s.to_dict())
    return due


def mark_subscription_sent(sub_id: str, success: bool = True) -> None:
    """Marca una suscripción como enviada."""
    subs = _load_subscriptions()
    for s in subs:
        if s.sub_id == sub_id:
            s.last_sent_at = time.time()
            s.last_status = "success" if success else "failed"
            break
    _save_subscriptions(subs)


def process_due_reports(send_func) -> dict:
    """Procesa las suscripciones pendientes y envía los informes.
    send_func(chat_id, content) -> bool"""
    due = get_due_subscriptions()
    sent_count = 0
    failed = 0
    for sub in due:
        ok = send_report_to_chat(
            chat_id=sub["chat_id"],
            report_type=sub["report_type"],
            telegram_send_func=send_func,
        )
        mark_subscription_sent(sub["sub_id"], ok)
        if ok:
            sent_count += 1
        else:
            failed += 1
    return {"sent": sent_count, "failed": failed, "total": len(due)}


# ============================================================
# Programación con scheduler de CYRA
# ============================================================

def run_due_reports_worker(send_func=None) -> dict:
    """Callback resolvible a nivel de módulo para procesar suscripciones pendientes."""
    sender = send_func
    if sender is None:
        from main import runloop_send_message
        sender = runloop_send_message
    return process_due_reports(sender)


def schedule_reports_worker(interval_minutes: int = 1) -> dict:
    """Programa el worker de informes cada N minutos usando el scheduler de CYRA."""
    try:
        from actions.scheduler import scheduler

        task_name = "CYRA:Reports:Worker de Informes"

        params = {
            "action": "create",
            "subject": task_name,
            "frequency": "interval",
            "interval_minutes": interval_minutes,
            "callback": "agent.reporting_telegram:run_due_reports_worker",
        }
        result = scheduler(params)
        return {"ok": True, "scheduler_result": result,
                "note": f"Revisa suscripciones cada {interval_minutes} min."}
    except Exception as e:
        _LOG.exception(f"No se pudo programar el worker: {e}")
        return {"ok": False, "error": str(e)}