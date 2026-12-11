# -*- coding: utf-8 -*-
"""
core/model_usage.py — Estimación y registro de uso de modelos (Sprint 5 / Punto 1).

OBJETIVO
=========
Los proveedores LLM retornan `usage` en formatos distintos (OpenAI, Anthropic,
Gemini, Ollama local). Para integrar `cyra-cost-tracker` automáticamente sin
romper firmas, este módulo:

1. ESTIMA tokens de input/output cuando el provider no los devuelve
   (heurística chars/4 para texto plano, ~3.5 para código).
2. REGISTRA cada llamada en `core.audit` con categoría `model_usage`
   (campos: provider, model, input_tokens, output_tokens, latency_ms).
3. EXPONE un helper `record_model_call()` que el cost-tracker consume.

CONSUMO
=======
    from core.model_usage import record_model_call
    record_model_call(
        provider="openrouter",
        model="anthropic/claude-sonnet-4-5",
        prompt="hola",
        response_text="Hola, ¿en qué puedo ayudarte?",
        latency_ms=1240.5,
        raw_usage=None,           # si lo tenemos del provider
    )

El cost-tracker lee estos eventos vía `audit.recent(category="model_usage")`
y los agrega al log de costos.

NOTE: este módulo es ADITIVO. Ninguna función existente se ve afectada.
"""
from __future__ import annotations

import time
from typing import Any


# Heurísticas de estimación de tokens.
# Fuente: regla práctica usada por OpenAI/Anthropic (1 token ≈ 4 chars en
# inglés; 1 token ≈ 0.75 palabras; en español la relación es ligeramente
# mayor por los acentos y la ñ). Para código, ~3.5 chars/token.
_CHARS_PER_TOKEN_TEXT = 4.0
_CHARS_PER_TOKEN_CODE = 3.5


def _estimate_tokens(text: str, *, code: bool = False) -> int:
    """Estimación heurística de tokens. Devuelve >= 1."""
    if not text:
        return 0
    ratio = _CHARS_PER_TOKEN_CODE if code else _CHARS_PER_TOKEN_TEXT
    return max(1, int(len(text) / ratio))


def _safe_call(fn, *args, **kwargs):
    """Ejecuta una función capturando cualquier excepción."""
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


def record_model_call(*,
                      provider: str,
                      model: str,
                      prompt: str = "",
                      response_text: str = "",
                      latency_ms: float = 0.0,
                      raw_usage: dict | None = None,
                      service: str = "",
                      is_code: bool = False) -> dict:
    """Registra una llamada a modelo en el audit log.

    Args:
        provider: "openrouter" | "gemini" | "anthropic" | "groq" | "ollama" | etc.
        model: id del modelo (string completo).
        prompt: texto enviado al modelo (se estiman tokens).
        response_text: respuesta (se estiman tokens).
        latency_ms: duración de la llamada.
        raw_usage: si el provider devolvió usage con tokens exactos, se prioriza.
        service: identificador de servicio adicional.
        is_code: si True, usa ratio chars/token más ajustado a código.

    Returns:
        El dict con los datos registrados (útil para que el caller muestre info).
    """
    in_tok = 0
    out_tok = 0
    if raw_usage:
        # Mapeo de campos comunes por provider.
        # OpenAI/OpenRouter: prompt_tokens, completion_tokens, total_tokens.
        # Anthropic: input_tokens, output_tokens.
        # Gemini: prompt_token_count, candidates_token_count, total_token_count.
        in_tok = int(
            raw_usage.get("prompt_tokens")
            or raw_usage.get("input_tokens")
            or raw_usage.get("prompt_token_count")
            or raw_usage.get("total_input_tokens")
            or 0
        )
        out_tok = int(
            raw_usage.get("completion_tokens")
            or raw_usage.get("output_tokens")
            or raw_usage.get("candidates_token_count")
            or raw_usage.get("total_output_tokens")
            or 0
        )
    if in_tok == 0:
        in_tok = _estimate_tokens(prompt, code=is_code)
    if out_tok == 0:
        out_tok = _estimate_tokens(response_text, code=is_code)

    event = {
        "category": "model_usage",
        "provider": provider,
        "model": model,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": in_tok + out_tok,
        "latency_ms": round(float(latency_ms or 0.0), 2),
        "ts": time.time(),
        "service": service or provider,
    }

    # 1) Audit log (estructurado)
    _safe_call(_audit_log_event, **event)

    # 2) Cost tracker (si está disponible)
    _safe_call(_cost_record, **event)

    return event


def _audit_log_event(**fields):
    """Empuja el evento al audit JSONL."""
    from core import audit
    category = fields.pop("category", "model_usage")
    audit.log_event(category=category, **fields)


def _cost_record(**fields):
    """Registra en cost-tracker. Import via importlib porque modules/
    no es un paquete Python (los módulos CYRA no tienen __init__.py).

    IMPORTANTE: Path.resolve() consulta el filesystem y devuelve el path
    con el case real. Usamos os.path.exists() para los chequeos finales
    porque es case-insensitive en Windows.
    """
    import os
    try:
        import importlib.util
        from pathlib import Path
        _base = Path(__file__).resolve().parent.parent
        # Buscar handler.py en varias ubicaciones posibles (case-insensitive).
        _candidates = [
            _base / "modules" / "cyra-cost-tracker" / "handler.py",
            _base.parent / "cyralamejordetodas" / "modules" / "cyra-cost-tracker" / "handler.py",
            _base.parent / "CYRALAMEJORDETODAS" / "modules" / "cyra-cost-tracker" / "handler.py",
        ]
        _handler_path = None
        for _cand in _candidates:
            if _cand.exists():
                _handler_path = _cand
                break
        if _handler_path is None:
            # Walk up the directory tree as last resort.
            _cur = _base
            for _ in range(4):
                _alt = _cur / "modules" / "cyra-cost-tracker" / "handler.py"
                if _alt.exists():
                    _handler_path = _alt
                    break
                _cur = _cur.parent
        if _handler_path is None or not _handler_path.exists():
            return
        _spec = importlib.util.spec_from_file_location(
            "_cyra_cost_tracker_handler", str(_handler_path))
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        _mod.cost_record_v2(
            model=fields.get("model", "unknown"),
            input_tokens=int(fields.get("input_tokens", 0)),
            output_tokens=int(fields.get("output_tokens", 0)),
            service=str(fields.get("service", fields.get("provider", "unknown"))),
            note=f"latency={fields.get('latency_ms', 0)}ms",
        )
    except Exception:
        pass


__all__ = [
    "record_model_call",
    "_estimate_tokens",
]
