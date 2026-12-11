# -*- coding: utf-8 -*-
"""Módulo: cyra-cost-tracker
=============================
Contabilidad de uso de APIs externas y modelos locales.

Sprint 4 / Camino 2 — Módulo NUEVO del roadmap `AUDITORIA_APIS_Y_MODULOS.md §2.4`.

FUENTES DE DATOS
================
1. `core.audit.recent(N)` → eventos `tool_call` y `config_change`.
2. `core.http_client.client_state(service)` → estado del circuit breaker.
3. `core.config_registry.get("cost_tracker.pricing")` → tabla de precios.
4. `core.health.scoreboard()` → disponibilidad de servicios.

TABLA DE PRECIOS (USD por 1K tokens)
====================================
Configurable vía `cyra_config.json → cost_tracker.pricing`. Defaults
alineados con precios públicos a 2026-08. Las claves son substrings del
nombre del modelo (case-insensitive) para que `openrouter/google/gemini-2.5-flash`
matchee `gemini`.

    "cost_tracker": {
      "pricing": {
        "gemini-flash":  [0.000075, 0.0003],
        "gemini-pro":    [0.00125,  0.005],
        "claude-sonnet": [0.003,    0.015],
        "claude-haiku":  [0.00025,  0.00125],
        "gpt-4o":        [0.0025,   0.01],
        "gpt-4o-mini":   [0.00015,  0.0006],
        "deepseek-r1":   [0.00055,  0.00219],
        "ollama":        [0.0,      0.0]
      },
      "currency": "USD",
      "save_to":  "config/cost_log.jsonl"
    }

USO
===
    from modules.cyra-cost-tracker.handler import cost_summary_v2
    out = cost_summary_v2(period="today")
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

# Estructura: este archivo vive en <repo>/modules/cyra-cost-tracker/handler.py.
# Para llegar al repo root hay que subir 2 niveles desde __file__.
BASE_DIR = Path(__file__).resolve().parent.parent.parent
LOG_PATH = BASE_DIR / "config" / "cost_log.jsonl"

# Precios por defecto (USD / 1K tokens): [input, output]
DEFAULT_PRICING = {
    "gemini-flash":  [0.000075, 0.0003],
    "gemini-pro":    [0.00125,  0.005],
    "claude-sonnet": [0.003,    0.015],
    "claude-haiku":  [0.00025,  0.00125],
    "gpt-4o":        [0.0025,   0.01],
    "gpt-4o-mini":   [0.00015,  0.0006],
    "deepseek-r1":   [0.00055,  0.00219],
    "ollama":        [0.0,      0.0],
}


def _get_pricing() -> dict[str, list[float]]:
    try:
        from core.config_registry import get_registry
        cfg_pricing = get_registry().get("cost_tracker.pricing", {}) or {}
        out = dict(DEFAULT_PRICING)
        out.update(cfg_pricing)
        return out
    except Exception:
        return dict(DEFAULT_PRICING)


def _match_pricing(model: str, pricing: dict) -> tuple[float, float]:
    """Devuelve (input_price, output_price) según el modelo. 0 si no matchea."""
    if not model:
        return 0.0, 0.0
    m = model.lower()
    for key, prices in pricing.items():
        if key.lower() in m:
            return float(prices[0]), float(prices[1])
    return 0.0, 0.0


def _period_window(period: str) -> tuple[float, float] | None:
    """Devuelve (t_start, t_end) en epoch, o None para 'all'."""
    now = time.time()
    if period == "hour":
        return now - 3600, now
    if period == "today":
        # desde medianoche local
        lt = time.localtime(now)
        start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0,
                            0, 0, lt.tm_isdst))
        return start, now
    if period == "week":
        return now - 7 * 86400, now
    if period == "month":
        return now - 30 * 86400, now
    if period == "all":
        return None
    return now - 86400, now  # default: 24h


def _load_log(since: float | None) -> list[dict]:
    """Lee cost_log.jsonl; si since es None, devuelve todo; sino filtra."""
    if not LOG_PATH.exists():
        return []
    out: list[dict] = []
    try:
        with LOG_PATH.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                ts = float(e.get("ts", 0))
                if since is None or ts >= since:
                    out.append(e)
    except Exception:
        pass
    return out


def _record_to_log(entry: dict) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Implementación subyacente.
# ---------------------------------------------------------------------------
def _cost_record_v2_impl(
    model: str = "",
    input_tokens: int = 0,
    output_tokens: int = 0,
    service: str = "unknown",
    note: str = "",
) -> dict:
    """Registra una imputación de costo manual (útil cuando el caller conoce tokens).

    Args:
        model: nombre del modelo (Gemini, Claude, GPT, Ollama).
        input_tokens: tokens de entrada.
        output_tokens: tokens de salida.
        service: identificador del servicio para agrupar.
        note: nota libre.
    """
    pricing = _get_pricing()
    in_p, out_p = _match_pricing(model, pricing)
    cost_usd = (input_tokens / 1000.0) * in_p + (output_tokens / 1000.0) * out_p
    entry = {
        "ts": time.time(),
        "model": model,
        "service": service,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "input_price_per_1k": in_p,
        "output_price_per_1k": out_p,
        "cost_usd": round(cost_usd, 6),
        "note": note,
    }
    _record_to_log(entry)
    return {"ok": True, "recorded": entry}


def _cost_summary_v2_impl(period: str = "today") -> dict:
    """Resumen de costos por modelo y por servicio en un período.

    Args:
        period: "hour" | "today" | "week" | "month" | "all" | "24h".
    """
    pricing = _get_pricing()
    window = _period_window(period)
    since = window[0] if window else None

    events = _load_log(since)

    by_model: dict[str, dict] = {}
    by_service: dict[str, float] = {}
    total_cost = 0.0
    total_in = 0
    total_out = 0

    for e in events:
        m = str(e.get("model", "unknown"))
        s = str(e.get("service", "unknown"))
        c = float(e.get("cost_usd", 0))
        ti = int(e.get("input_tokens", 0))
        to = int(e.get("output_tokens", 0))
        total_cost += c
        total_in += ti
        total_out += to
        by_service[s] = by_service.get(s, 0.0) + c
        bm = by_model.setdefault(m, {"cost_usd": 0.0,
                                      "input_tokens": 0,
                                      "output_tokens": 0,
                                      "calls": 0})
        bm["cost_usd"] += c
        bm["input_tokens"] += ti
        bm["output_tokens"] += to
        bm["calls"] += 1

    # Enriquecer con info del circuit breaker (cuántas llamadas se evitaron).
    cb_state: dict = {}
    try:
        from core.http_client import client_state
        for service in ("openrouter", "gemini", "anthropic", "ollama",
                        "telegram", "weather", "rss"):
            try:
                cb_state[service] = client_state(service)
            except Exception:
                pass
    except Exception:
        pass

    return {
        "ok": True,
        "period": period,
        "window_start": window[0] if window else None,
        "window_end": window[1] if window else None,
        "totals": {
            "cost_usd": round(total_cost, 6),
            "input_tokens": total_in,
            "output_tokens": total_out,
            "calls": len(events),
        },
        "by_model": by_model,
        "by_service": {k: round(v, 6) for k, v in by_service.items()},
        "circuit_breakers": cb_state,
        "pricing_snapshot": {k: v for k, v in pricing.items()},
    }


def _cost_alerts_v2_impl(threshold_usd: float = 1.0,
                         period: str = "today") -> dict:
    """Devuelve alertas cuando el gasto por servicio supera un umbral.

    Args:
        threshold_usd: umbral en USD para disparar alerta.
        period: ventana de tiempo (default "today").
    """
    summary = _cost_summary_v2_impl(period=period)
    alerts = []
    for svc, cost in (summary.get("by_service") or {}).items():
        if cost >= threshold_usd:
            alerts.append({
                "service": svc,
                "cost_usd": cost,
                "threshold_usd": threshold_usd,
                "severity": "high" if cost >= threshold_usd * 2 else "medium",
            })
    alerts.sort(key=lambda a: -a["cost_usd"])
    return {
        "ok": True,
        "period": period,
        "threshold_usd": threshold_usd,
        "alerts": alerts,
        "total_cost_usd": summary["totals"]["cost_usd"],
    }


# ---------------------------------------------------------------------------
# Legacy-compat.
# ---------------------------------------------------------------------------
def cost_tracker(parameters: dict, player=None, speak=None):
    """Legacy: enruta según parameters['action']."""
    action = "summary"
    if isinstance(parameters, dict):
        action = str(parameters.get("action") or "summary").lower()
    period = "today"
    if isinstance(parameters, dict):
        period = str(parameters.get("period") or "today")
    if action == "record":
        return cost_record_v2(
            model=str(parameters.get("model", "")),
            input_tokens=int(parameters.get("input_tokens", 0)),
            output_tokens=int(parameters.get("output_tokens", 0)),
            service=str(parameters.get("service", "unknown")),
            note=str(parameters.get("note", "")),
        )
    if action == "alerts":
        return cost_alerts_v2(
            threshold_usd=float(parameters.get("threshold_usd", 1.0)),
            period=period,
        )
    return cost_summary_v2(period=period)


# ---------------------------------------------------------------------------
# v2 — adoptadas con @cyra_tool.
# ---------------------------------------------------------------------------
try:
    from core.tool_decorators import cyra_tool

    cost_record_v2 = cyra_tool(
        name="cost_record_v2",
        description=(
            "Registra una imputación de costo manual (cuando el caller conoce "
            "los tokens consumidos). Guarda en config/cost_log.jsonl."
        ),
        permissions=["filesystem"],
        latency_hint="fast",
        dry_run_safe=False,   # side-effect: escribe a disco
    )(_cost_record_v2_impl)

    cost_summary_v2 = cyra_tool(
        name="cost_summary_v2",
        description=(
            "Resumen de costos por modelo y por servicio en un período "
            "(hour/today/week/month/all). Incluye estado de circuit breakers."
        ),
        permissions=["filesystem"],
        latency_hint="fast",
        dry_run_safe=True,
    )(_cost_summary_v2_impl)

    cost_alerts_v2 = cyra_tool(
        name="cost_alerts_v2",
        description=(
            "Devuelve alertas cuando el gasto por servicio supera un umbral "
            "en USD durante un período."
        ),
        permissions=["filesystem"],
        latency_hint="fast",
        dry_run_safe=True,
    )(_cost_alerts_v2_impl)

except Exception:  # noqa: BLE001
    cost_record_v2 = _cost_record_v2_impl
    cost_summary_v2 = _cost_summary_v2_impl
    cost_alerts_v2 = _cost_alerts_v2_impl
