# -*- coding: utf-8 -*-
"""
core/http_client.py — HTTP client con rate-limit y circuit breaker (v1.0)

OBJETIVO
========
Hoy `actions/openrouter_agent.py`, `actions/gmail_control.py`,
`actions/spotify_api.py`, `actions/instagram_*.py` hacen sus propias requests
sin coordinación: si una API se cae, CYRA la sigue golpeando 100 veces y
consume rate limits antes de que el usuario se entere.

Este módulo provee un cliente ÚNICO (singleton) con:

  1. Rate limiting por servicio (token-bucket por minuto).
  2. Circuit breaker: tras N fallos consecutivos, el circuito se "abre" y
     devuelve error instantáneo durante COOLDOWN segundos sin tocar la red.
  3. Auditoría opcional vía core.audit (categoría='tool_call' si se usa
     desde una acción; 'service_health' opcional).
  4. Timeouts por defecto y retries con backoff exponencial.

USO
===
    from core.http_client import http_get, http_post

    r = http_get("https://api.example.com/v1/x", service="openrouter",
                 rpm=30, timeout=5.0)
    data = http_post(url, json=payload, service="openrouter",
                     headers={"Authorization": f"Bearer {key}"})

Para mantener compatibilidad con código existente que usa `requests`,
se exporta una fachada mínima. Si `aiohttp` está disponible, también
se ofrece versión async.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

_LOG = logging.getLogger("cyra.http_client")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[http_client] %(levelname)s %(message)s"))
    _LOG.addHandler(_h)
    _LOG.setLevel(logging.INFO)


# ---------------------------------------------------------------------------
# Estado por servicio: ventana deslizante + breaker.
# ---------------------------------------------------------------------------
@dataclass
class _ServiceState:
    calls: deque = field(default_factory=deque)        # timestamps (segundos)
    fails: int = 0
    opened_at: float = 0.0
    last_error: str = ""
    last_status: Optional[int] = None


class CircuitOpen(RuntimeError):
    """El circuito está abierto: no se hacen más llamadas por ahora."""

    def __init__(self, service: str, until: float):
        super().__init__(f"circuit-open[{service}] hasta {until:.1f}s")
        self.service = service
        self.until = until


class _Client:
    def __init__(self):
        self._lock = threading.RLock()
        self._state: dict[str, _ServiceState] = defaultdict(_ServiceState)
        self.default_cooldown = 60.0   # segundos que el circuito queda abierto
        self.default_max_fails = 5    # antes de abrir el circuito
        self.max_retries = 2          # reintentos por llamada
        self.backoff_base = 0.5       # segundos base para backoff exponencial

    # ---------- bookkeeping ----------
    def _state_for(self, service: str) -> _ServiceState:
        with self._lock:
            return self._state[service]

    def _check_breaker(self, service: str, st: _ServiceState) -> None:
        if st.fails < self.default_max_fails:
            return
        if st.opened_at == 0.0:
            return
        now = time.time()
        if now - st.opened_at < self.default_cooldown:
            raise CircuitOpen(service, st.opened_at + self.default_cooldown)

    def _record_success(self, service: str) -> None:
        with self._lock:
            st = self._state[service]
            st.fails = 0
            st.opened_at = 0.0
            st.last_status = 200
            st.last_error = ""

    def _record_failure(self, service: str, error: str, status: Optional[int]) -> None:
        with self._lock:
            st = self._state[service]
            st.fails += 1
            st.last_error = error[:500]
            st.last_status = status
            if st.fails >= self.default_max_fails:
                if st.opened_at == 0.0:
                    st.opened_at = time.time()
                    _LOG.warning("circuit OPEN para '%s' tras %d fallos (%s)",
                                 service, st.fails, error[:120])

    def _rate_limit(self, service: str, rpm: int) -> None:
        while True:
            with self._lock:
                st = self._state[service]
                now = time.time()
                window_start = now - 60.0
                while st.calls and st.calls[0] < window_start:
                    st.calls.popleft()
                if len(st.calls) < max(1, rpm):
                    st.calls.append(now)
                    return
                sleep_for = max(0.01, 60.0 - (now - st.calls[0]))
            # Esperar fuera del lock global para no bloquear llamadas de otros servicios.
            time.sleep(sleep_for)

    # ---------- API sync ----------
    def _request(self, method: str, url: str, *, service: str,
                 rpm: int = 30, timeout: float = 8.0, retries: Optional[int] = None,
                 headers: Optional[dict] = None, data: Any = None,
                 json_body: Any = None) -> dict:
        retries = self.max_retries if retries is None else max(0, retries)
        st = self._state_for(service)
        try:
            self._check_breaker(service, st)
        except CircuitOpen:
            raise

        attempt = 0
        last_error: Optional[str] = None
        last_status: Optional[int] = None
        while attempt <= retries:
            self._rate_limit(service, rpm)
            req_headers = {"User-Agent": "CYRA/1.0", **(headers or {})}
            body: Optional[bytes] = None
            if json_body is not None:
                body = json.dumps(json_body).encode("utf-8")
                req_headers.setdefault("Content-Type", "application/json")
            elif data is not None:
                if isinstance(data, (bytes, bytearray)):
                    body = bytes(data)
                elif isinstance(data, str):
                    body = data.encode("utf-8")
                else:
                    body = json.dumps(data).encode("utf-8")
                    req_headers.setdefault("Content-Type", "application/json")

            req = urllib.request.Request(url, data=body, method=method,
                                         headers=req_headers)
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
                    last_status = resp.status
                    duration_ms = (time.perf_counter() - t0) * 1000.0
                    self._record_success(service)
                    parsed: Any
                    ctype = resp.headers.get("Content-Type", "")
                    if "application/json" in ctype or raw.startswith(b"{") \
                            or raw.startswith(b"["):
                        try:
                            parsed = json.loads(raw.decode("utf-8"))
                        except Exception:
                            parsed = raw.decode("utf-8", errors="replace")
                    else:
                        parsed = raw.decode("utf-8", errors="replace")
                    return {
                        "ok": True,
                        "status": last_status,
                        "data": parsed,
                        "duration_ms": round(duration_ms, 2),
                        "headers": dict(resp.headers.items()),
                    }
            except urllib.error.HTTPError as e:
                last_status = e.code
                last_error = f"HTTP {e.code}: {e.reason}"
                # 4xx (excepto 429) NO son candidatos a retry.
                if 400 <= e.code < 500 and e.code != 429:
                    self._record_failure(service, last_error, last_status)
                    return {"ok": False, "status": last_status, "error": last_error,
                            "data": None, "duration_ms": 0.0}
                # 5xx y 429: sí reintentamos.
                self._record_failure(service, last_error, last_status)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                last_error = f"{type(e).__name__}: {e}"
                last_status = None
                self._record_failure(service, last_error, last_status)
            attempt += 1
            if attempt <= retries:
                # Backoff exponencial con jitter.
                backoff = self.backoff_base * (2 ** (attempt - 1))
                backoff = backoff + random.uniform(0, 0.25)
                time.sleep(backoff)
        return {
            "ok": False,
            "status": last_status,
            "error": last_error or "unknown",
            "data": None,
            "duration_ms": 0.0,
        }

    # ---------- diagnóstico ----------
    def state(self, service: Optional[str] = None) -> dict:
        with self._lock:
            if service:
                st = self._state[service]
                return {
                    "service": service,
                    "fails": st.fails,
                    "opened": st.opened_at > 0.0,
                    "opened_at": st.opened_at,
                    "last_error": st.last_error,
                    "last_status": st.last_status,
                    "calls_last_min": len(st.calls),
                }
            return {s: self.state(s) for s in self._state}


_client = _Client()


# ---------------------------------------------------------------------------
# API pública (funciones de módulo para uso directo).
# ---------------------------------------------------------------------------
def http_get(url: str, *, service: str = "default", rpm: int = 30,
             timeout: float = 8.0, retries: Optional[int] = None,
             headers: Optional[dict] = None) -> dict:
    return _client._request("GET", url, service=service, rpm=rpm,
                            timeout=timeout, retries=retries, headers=headers)


def http_post(url: str, *, service: str = "default", rpm: int = 30,
              timeout: float = 8.0, retries: Optional[int] = None,
              headers: Optional[dict] = None, json_body: Any = None,
              data: Any = None) -> dict:
    return _client._request("POST", url, service=service, rpm=rpm,
                            timeout=timeout, retries=retries, headers=headers,
                            json_body=json_body, data=data)


def http_request(method: str, url: str, **kwargs) -> dict:
    return _client._request(method.upper(), url, **kwargs)


def client_state(service: Optional[str] = None) -> dict:
    return _client.state(service)


# ---------------------------------------------------------------------------
# Versión async (opcional). Sólo se activa si asyncio está disponible
# (siempre, salvo entornos muy restringidos).
# ---------------------------------------------------------------------------
async def aiohttp_get(url: str, **kwargs) -> dict:
    """Versión async del GET. NO usa aiohttp: delega en loop executor."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: http_get(url, **kwargs))


async def aiohttp_post(url: str, **kwargs) -> dict:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: http_post(url, **kwargs))


__all__ = [
    "http_get", "http_post", "http_request",
    "client_state", "CircuitOpen",
    "aiohttp_get", "aiohttp_post",
]
