"""
daily_trading_plan.py — Plan Diario de Trading para CYRA.

Genera, presenta y ejecuta un **plan diario** que agrupa múltiples recomendaciones
de inversión en un solo evento, pidiendo confirmación única al usuario por la mañana.

Flujo:
  1. A la hora programada (default 09:00), CYRA analiza la cartera en Cocos.
  2. Genera un DailyPlan con todas las operaciones recomendadas.
  3. Envía el plan al usuario por Telegram/UI con resumen claro.
  4. Espera una sola confirmación: "aprobar" / "modificar" / "rechazar".
  5. Si aprueba, ejecuta todas las operaciones aprobadas en lote.
  6. Persiste el plan (con estado y resultado) en el Vault.

El usuario sólo confirma UNA VEZ al día, no cada operación individual.

Ejemplo de uso:

    from agent.daily_trading_plan import (
        build_daily_plan, execute_daily_plan, schedule_daily_analysis,
    )

    # Generar plan
    plan = build_daily_plan()
    print(plan.summary_text())

    # El usuario confirma (con su callback o por Telegram)
    plan.user_approved = True

    # Ejecutar
    result = execute_daily_plan(plan, confirm_callback=telegram_callback)
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional

_LOG = logging.getLogger("cyra.daily_trading_plan")

# Persistencia en Vault
_DAILY_PLANS_FILE = "daily_plans.jsonl"


def _vault_dir() -> Path:
    try:
        from actions.obsidian_brain import get_vault_dir
        base = Path(str(get_vault_dir()))
    except Exception:
        base = Path.home() / "ObsidianVault"
    p = base / "CYRA_Agents" / "Trading"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ============================================================
# Modelo de Datos: DailyTradingPlan
# ============================================================

@dataclass
class PlannedOperation:
    """Una operación individual dentro de un plan diario."""
    op_id: str = ""
    symbol: str = ""
    market: str = ""  # ACCION / CEDEAR / PLAZO_FIJO
    side: str = "buy"  # buy / sell
    quantity: float = 0.0
    expected_price: float = 0.0
    expected_amount: float = 0.0  # ARS
    rationale: str = ""
    confidence: float = 0.0
    priority: int = 1  # 1=alta, 2=media, 3=baja

    # Resultado después de ejecutar
    status: str = "PENDING"  # PENDING / APPROVED / REJECTED / EXECUTED / FAILED
    executed_order_id: str = ""
    error_message: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DailyTradingPlan:
    """Plan diario de inversiones."""
    plan_id: str = ""
    created_at: float = 0.0
    date: str = ""  # YYYY-MM-DD

    # Snapshot de cartera al momento del análisis
    available_cash_ars: float = 0.0
    available_cash_usd: float = 0.0
    total_positions: int = 0

    # Operaciones propuestas (ordenadas por priority ascendente)
    operations: List[PlannedOperation] = field(default_factory=list)

    # Estado del plan
    state: str = "PENDING"  # PENDING / APPROVED / REJECTED / PARTIAL / EXECUTED
    user_approved: bool = False
    user_approved_at: Optional[float] = None

    # Resumen
    total_invest_ars: float = 0.0
    total_invest_usd: float = 0.0
    estimated_daily_yield_ars: float = 0.0  # Estimación de rendimiento diario

    # Resultados
    executed_operations: List[dict] = field(default_factory=list)
    failed_operations: List[dict] = field(default_factory=list)

    def summary_text(self) -> str:
        """Resumen legible del plan para enviar al usuario."""
        lines = [
            f"📅 *Plan diario de trading — {self.date}*",
            "",
            f"💰 Saldo ARS: ${self.available_cash_ars:,.2f}",
            f"💰 Saldo USD: USD {self.available_cash_usd:,.2f}",
            f"📊 Posiciones actuales: {self.total_positions}",
            "",
        ]
        if not self.operations:
            lines.append("Sin operaciones recomendadas hoy.")
            return "\n".join(lines)

        lines.append(f"🎯 *{len(self.operations)} operaciones recomendadas*")
        lines.append(f"💵 Inversión total: ${self.total_invest_ars:,.2f} ARS + USD {self.total_invest_usd:,.2f}")
        if self.estimated_daily_yield_ars > 0:
            lines.append(f"📈 Rendimiento diario estimado: ~${self.estimated_daily_yield_ars:,.2f}")
        lines.append("")

        for i, op in enumerate(self.operations, 1):
            emoji = "🟢" if op.side == "buy" else "🔴"
            priority = "⏫" if op.priority == 1 else ("➡️" if op.priority == 2 else "⏬")
            lines.append(
                f"{i}. {emoji} {op.side.upper()} {op.quantity:g} `{op.symbol}` ({op.market}) "
                f"{priority}"
            )
            lines.append(f"   💵 ~${op.expected_amount:,.2f} ARS — {op.rationale[:80]}")
            lines.append("")

        lines.append("¿Aprobás este plan? Respondé: *aprobar* / *rechazar* / *modificar <n>*")
        return "\n".join(lines)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["operations"] = [op.to_dict() for op in self.operations]
        return d


# ============================================================
# Generación del Plan Diario
# ============================================================

def _estimate_yield_pct(market: str) -> float:
    """Estimación de rendimiento diario esperado según mercado (%)."""
    # Aproximaciones; pueden afinarse con datos reales
    return {
        "PLAZO_FIJO": 0.0003,    # ~0.03%/día (TNA ~80% anual / 365)
        "CEDEAR": 0.0008,         # ~0.08%/día promedio histórico
        "ACCION": 0.0012,         # ~0.12%/día promedio histórico
        "BONO": 0.0004,
        "DOLAR": 0.0000,
    }.get(market, 0.0005)


def build_daily_plan(endpoint: str = "http://localhost:9222",
                      max_operations: int = 5) -> DailyTradingPlan:
    """Lee el portfolio y construye un plan diario con todas las recomendaciones."""
    from actions.cocos_trading import (
        read_portfolio, analyze_portfolio, Recommendation,
    )

    snap = read_portfolio(endpoint=endpoint)
    recs = analyze_portfolio(snap)

    plan = DailyTradingPlan(
        plan_id=f"plan_{int(time.time())}",
        created_at=time.time(),
        date=datetime.now().strftime("%Y-%m-%d"),
        available_cash_ars=snap.available_cash_ars,
        available_cash_usd=snap.available_cash_usd,
        total_positions=len(snap.positions),
        state="PENDING",
    )

    # Convertir recomendaciones a operaciones planificadas
    priority_counter = 1
    total_invest_ars = 0.0
    total_invest_usd = 0.0
    estimated_yield = 0.0

    for r in recs:
        if r.action not in {"buy", "sell"}:
            continue

        op = PlannedOperation(
            op_id=f"op_{plan.plan_id}_{priority_counter}",
            symbol=r.symbol,
            market=r.market,
            side=r.action,
            quantity=r.suggested_quantity,
            expected_price=r.suggested_price,
            expected_amount=r.expected_amount,
            rationale=r.rationale,
            confidence=r.confidence,
            priority=priority_counter,
        )
        plan.operations.append(op)
        priority_counter += 1

        # Acumular totales
        if r.market == "PLAZO_FIJO":
            total_invest_ars += r.expected_amount
        elif r.market == "CEDEAR" and r.action == "buy":
            total_invest_usd += r.expected_amount
        else:
            total_invest_ars += r.expected_amount

        # Estimación de rendimiento diario
        if r.action == "buy":
            estimated_yield += r.expected_amount * _estimate_yield_pct(r.market)

        if len(plan.operations) >= max_operations:
            break

    plan.total_invest_ars = total_invest_ars
    plan.total_invest_usd = total_invest_usd
    plan.estimated_daily_yield_ars = estimated_yield

    _persist_plan(plan)
    _LOG.info(f"Plan diario {plan.plan_id} generado con {len(plan.operations)} operaciones")
    return plan


# ============================================================
# Ejecución del Plan
# ============================================================

def execute_daily_plan(plan: DailyTradingPlan,
                       confirm_callback: Optional[Any] = None,
                       endpoint: str = "http://localhost:9222",
                       dry_run: bool = True) -> dict:
    """Ejecuta las operaciones del plan, pidiendo UNA SOLA confirmación global.
    """
    from actions.cocos_trading import execute_order

    if not plan.operations:
        plan.state = "EXECUTED"
        _persist_plan(plan)
        return {"ok": True, "plan": plan.to_dict(),
                "executed": [], "failed": [],
                "message": "Plan vacío; nada que ejecutar."}

    # Una sola confirmación global
    summary = (
        f"Plan diario: {len(plan.operations)} operaciones — "
        f"${plan.total_invest_ars:,.2f} ARS + USD {plan.total_invest_usd:,.2f} — "
        f"yield estimado ~${plan.estimated_daily_yield_ars:,.2f}/día"
    )

    if confirm_callback:
        approved = bool(confirm_callback(summary))
        if not approved:
            plan.state = "REJECTED"
            _persist_plan(plan)
            return {"ok": False, "plan": plan.to_dict(),
                    "executed": [], "failed": [],
                    "message": "Plan rechazado por el usuario."}
        plan.user_approved = True
        plan.user_approved_at = time.time()
    else:
        # Sin callback => abortar salvo dry_run explícito
        plan.state = "FAILED"
        _persist_plan(plan)
        return {"ok": False, "plan": plan.to_dict(),
                "executed": [], "failed": [],
                "message": "Sin callback de confirmación; abortado."}

    plan.state = "APPROVED"

    # Ejecutar cada operación
    executed = []
    failed = []
    for op in plan.operations:
        try:
            order = execute_order(
                symbol=op.symbol,
                market=op.market,
                side=op.side,
                quantity=op.quantity,
                price=op.expected_price,
                confirm_callback=None,  # Ya confirmamos globalmente
                dry_run=dry_run,
                endpoint=endpoint,
            )
            op.status = order.status
            op.executed_order_id = order.order_id
            if order.status in {"EXECUTED", "DRY_RUN"}:
                op.status = order.status
                executed.append(op.to_dict())
            else:
                op.status = order.status
                op.error_message = order.notes
                failed.append(op.to_dict())
        except Exception as e:
            op.status = "FAILED"
            op.error_message = str(e)
            failed.append(op.to_dict())

    # Estado final del plan
    if failed and not executed:
        plan.state = "FAILED"
    elif failed and executed:
        plan.state = "PARTIAL"
    else:
        plan.state = "EXECUTED" if not dry_run else "DRY_RUN"

    plan.executed_operations = executed
    plan.failed_operations = failed
    _persist_plan(plan)

    _LOG.info(
        f"Plan {plan.plan_id} ejecutado: {len(executed)} OK, {len(failed)} fallos, "
        f"estado={plan.state}"
    )
    return {"ok": plan.state not in {"FAILED", "REJECTED"},
            "plan": plan.to_dict(),
            "executed": executed,
            "failed": failed,
            "message": f"Estado: {plan.state}"}


# ============================================================
# Persistencia y Scheduler
# ============================================================

def _persist_plan(plan: DailyTradingPlan) -> None:
    p = _vault_dir() / _DAILY_PLANS_FILE
    try:
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(plan.to_dict(), ensure_ascii=False) + "\n")
    except Exception as e:
        _LOG.error(f"No pude guardar plan: {e}")


def get_today_plan() -> Optional[dict]:
    """Devuelve el plan de hoy si existe."""
    today = datetime.now().strftime("%Y-%m-%d")
    p = _vault_dir() / _DAILY_PLANS_FILE
    if not p.exists():
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                    if d.get("date") == today:
                        return d
                except Exception:
                    continue
    except Exception:
        pass
    return None


def list_recent_plans(days: int = 7) -> list[dict]:
    """Lista los últimos N días de planes."""
    p = _vault_dir() / _DAILY_PLANS_FILE
    if not p.exists():
        return []
    cutoff = time.time() - days * 86400
    out = []
    try:
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    d = json.loads(line)
                    if d.get("created_at", 0) >= cutoff:
                        out.append(d)
                except Exception:
                    continue
    except Exception:
        pass
    return out


# ============================================================
# Scheduler Diario (usando el scheduler de CYRA)
# ============================================================

def _daily_run(confirm_callback: Optional[Any] = None, dry_run: bool = True):
    """Callback resolvible a nivel de módulo para el plan diario de trading."""
    plan = build_daily_plan()
    return execute_daily_plan(
        plan, confirm_callback=confirm_callback, dry_run=dry_run
    )


def schedule_daily_analysis(hour: int = 9, minute: int = 0,
                              confirm_callback: Optional[Any] = None,
                              dry_run: bool = True) -> dict:
    """Programa el análisis diario para que se ejecute a la hora indicada.
    Usa actions/scheduler.py (que delega a recordatorios.py).
    """
    try:
        from actions.scheduler import scheduler

        task_name = "CYRA:Trading:Análisis diario"
        params = {
            "action": "create",
            "subject": task_name,
            "frequency": "daily",
            "hour": hour,
            "minute": minute,
            "callback": "agent.daily_trading_plan:_daily_run",
        }
        result = scheduler(params)
        return {"ok": True, "scheduler_result": result,
                "scheduled_at": f"{hour:02d}:{minute:02d}",
                "note": "El análisis diario se generará a esa hora y pedirá tu confirmación una sola vez."}
    except Exception as e:
        _LOG.exception(f"No se pudo programar el análisis diario: {e}")
        return {"ok": False, "error": str(e)}


# ============================================================
# Flujo de Telegram — interacción de aprobación
# ============================================================

def handle_plan_response(plan_id: str, user_response: str,
                         confirm_callback: Optional[Any] = None,
                         dry_run: bool = True) -> dict:
    """Procesa la respuesta del usuario al plan diario.

    user_response ∈ {"aprobar", "rechazar", "modificar <n>"}
    """
    from pathlib import Path

    p = _vault_dir() / _DAILY_PLANS_FILE
    if not p.exists():
        return {"ok": False, "error": "No hay planes guardados."}

    # Encontrar el plan por id
    plan_data = None
    try:
        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                    if d.get("plan_id") == plan_id:
                        plan_data = d
                        break
                except Exception:
                    continue
    except Exception:
        pass

    if not plan_data:
        return {"ok": False, "error": f"Plan {plan_id} no encontrado."}

    # Reconstruir DailyTradingPlan
    plan = DailyTradingPlan(
        plan_id=plan_data["plan_id"],
        created_at=plan_data["created_at"],
        date=plan_data["date"],
        available_cash_ars=plan_data["available_cash_ars"],
        available_cash_usd=plan_data["available_cash_usd"],
        total_positions=plan_data["total_positions"],
        operations=[PlannedOperation(**op) for op in plan_data["operations"]],
        state=plan_data.get("state", "PENDING"),
    )

    resp = user_response.lower().strip()

    if resp in {"aprobar", "si", "sí", "yes", "ok", "ok!", "dale", "go", "run"}:
        return execute_daily_plan(plan, confirm_callback=confirm_callback, dry_run=dry_run)
    elif resp in {"rechazar", "no", "cancelar", "cancel"}:
        plan.state = "REJECTED"
        _persist_plan(plan)
        return {"ok": True, "message": "Plan rechazado. Sin operaciones."}
    elif resp.startswith("modificar"):
        # Modificar índice remueve la operación
        try:
            idx = int(resp.split()[-1]) - 1
            if 0 <= idx < len(plan.operations):
                removed = plan.operations.pop(idx)
                _persist_plan(plan)
                return {"ok": True,
                        "message": f"Operación {idx+1} ({removed.symbol}) removida.",
                        "plan": plan.to_dict()}
            return {"ok": False, "error": f"Índice {idx+1} fuera de rango."}
        except Exception as e:
            return {"ok": False, "error": f"Uso: 'modificar <n>'. {e}"}
    else:
        return {"ok": False, "error": f"Respuesta no reconocida: {user_response}"}