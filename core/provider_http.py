# -*- coding: utf-8 -*-
"""
core/provider_http.py — Servidor HTTP local para el wizard de providers (Sprint 7).

PROPÓSITO
=========
La UI (Interfaz/index.html) necesita consumir el wizard via HTTP porque
main.py NO expone pywebview.api. Este módulo provee un mini servidor
HTTP en un thread daemon que sirve /api/providers, /api/chosen, /api/choose,
/api/save_key, /api/state, /api/missing.

ENDPOINTS
=========
  GET  /api/state           → api_full_state()
  GET  /api/providers       → api_list_providers()
  GET  /api/chosen          → api_get_chosen()
  POST /api/choose          → api_choose(body.provider_id)
  POST /api/save_key        → api_save_api_key(body.secret_name, body.value)
  GET  /api/missing         → api_missing_apis()
  GET  /api/cost/today      → api_cost_today()
  GET  /health              → {"ok": True} (health check del servidor)

  Content-Type: application/json en todas las respuestas.

USO
===
    from core.provider_http import start_provider_server
    thread = start_provider_server(port=8765)
    # El servidor corre en background; cuando el proceso termina, muere.

CONFIGURACIÓN
=============
- Puerto por defecto: 8765 (puede cambiarse con env CYRA_PROVIDER_PORT).
- Solo escucha en 127.0.0.1 (loopback) — nunca expone a la red.
- No autentica: si el usuario puede abrir un navegador en localhost, ya tiene
  acceso al filesystem del usuario. El aislamiento es suficiente.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

_MAX_BODY_BYTES = 1_048_576  # 1 MB max JSON payload


def _is_loopback_origin(origin: str) -> bool:
    """True only for explicit http://127.0.0.1[:port] or http://localhost[:port]."""
    if not origin or origin == "null":
        return False
    try:
        parsed = urlparse(origin)
        return parsed.scheme in ("http", "https") and parsed.hostname in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


def _cors_origin(handler: BaseHTTPRequestHandler) -> str | None:
    origin = (handler.headers.get("Origin") or "").strip()
    if _is_loopback_origin(origin):
        return origin
    return None

_LOG = logging.getLogger("cyra.provider_http")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter(
        "[provider_http] %(levelname)s %(message)s"))
    _LOG.addHandler(_h)
    _LOG.setLevel(logging.INFO)


def _json_response(handler: BaseHTTPRequestHandler,
                   status: int, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    allowed_origin = _cors_origin(handler)
    if allowed_origin:
        handler.send_header("Access-Control-Allow-Origin", allowed_origin)
        handler.send_header("Vary", "Origin")
        handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.end_headers()
    handler.wfile.write(body)


def _read_json_body(handler: BaseHTTPRequestHandler) -> dict:
    """Lee el body JSON acotado a _MAX_BODY_BYTES; devuelve {} si vacío/inválido."""
    try:
        length = int(handler.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        return {}
    if length <= 0 or length > _MAX_BODY_BYTES:
        return {}
    raw = handler.rfile.read(length)
    try:
        data = json.loads(raw.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _make_handler() -> type:
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            _LOG.debug(format, *args)

        def do_OPTIONS(self):
            # CORS preflight restricted to loopback origins.
            allowed_origin = _cors_origin(self)
            if not allowed_origin and self.headers.get("Origin"):
                self.send_response(403)
                self.end_headers()
                return
            self.send_response(204)
            if allowed_origin:
                self.send_header("Access-Control-Allow-Origin", allowed_origin)
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods",
                             "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self):
            from core.provider_api import (
                api_full_state, api_list_providers, api_get_chosen,
                api_missing_apis, api_cost_today,
            )
            path = self.path.split("?", 1)[0]
            try:
                if path == "/api/state":
                    _json_response(self, 200, api_full_state())
                elif path == "/api/providers":
                    _json_response(self, 200, api_list_providers())
                elif path == "/api/chosen":
                    _json_response(self, 200, api_get_chosen())
                elif path == "/api/missing":
                    _json_response(self, 200, api_missing_apis())
                elif path == "/api/cost/today":
                    _json_response(self, 200, api_cost_today())
                elif path == "/health":
                    _json_response(self, 200, {"ok": True})
                else:
                    _json_response(self, 404, {"ok": False,
                                                "error": f"not found: {path}"})
            except Exception as e:
                _LOG.exception("GET %s failed", path)
                _json_response(self, 500, {"ok": False,
                                            "error": f"{type(e).__name__}: {e}"})

        def do_POST(self):
            from core.provider_api import api_choose, api_save_api_key
            origin = (self.headers.get("Origin") or "").strip()
            if origin and not _is_loopback_origin(origin):
                _json_response(self, 403, {"ok": False, "error": "forbidden origin"})
                return
            path = self.path.split("?", 1)[0]
            body = _read_json_body(self)
            try:
                if path == "/api/choose":
                    provider_id = (body.get("provider_id") or "").strip()
                    result = api_choose(provider_id)
                    status = 200 if result.get("ok") else 400
                    _json_response(self, status, result)
                elif path == "/api/save_key":
                    secret_name = (body.get("secret_name") or "").strip()
                    value = body.get("value") or ""
                    result = api_save_api_key(secret_name, value)
                    status = 200 if result.get("ok") else 400
                    _json_response(self, status, result)
                elif path == "/api/save_provider":
                    from core.provider_api import api_save_provider
                    provider_id = (body.get("provider_id") or "").strip()
                    value = body.get("value") or ""
                    secret_name = body.get("secret_name")
                    result = api_save_provider(provider_id, value, secret_name)
                    status = 200 if result.get("ok") else 400
                    _json_response(self, status, result)
                else:
                    _json_response(self, 404, {"ok": False,
                                                "error": f"not found: {path}"})
            except Exception as e:
                _LOG.exception("POST %s failed", path)
                _json_response(self, 500, {"ok": False,
                                            "error": f"{type(e).__name__}: {e}"})

    return _Handler


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer con allow_reuse_address=True para que shutdown()
    libere el puerto inmediatamente."""
    allow_reuse_address = True


_SERVERS: list = []   # type: ignore[type-arg]   # (httpd, thread) running


def start_provider_server(host: str = "127.0.0.1",
                          port: int | None = None) -> ThreadingHTTPServer | None:
    """Arranca el servidor HTTP en un thread daemon. Devuelve la instancia del
    servidor o lanza OSError si el puerto está ocupado."""
    if port is None:
        port = int(os.environ.get("CYRA_PROVIDER_PORT", "8765"))
    try:
        httpd = _ReusableThreadingHTTPServer((host, port), _make_handler())
    except OSError as e:
        _LOG.error(f"No se pudo iniciar en http://{host}:{port}: {e}")
        raise
    thread = threading.Thread(
        target=httpd.serve_forever, daemon=True,
        name="CYRA-provider-http")
    thread.start()
    _SERVERS.append((httpd, thread))
    _LOG.info(f"Servidor de providers en http://{host}:{port}")
    return httpd


def stop_all_servers(timeout: float = 2.0) -> None:
    """Detiene todos los servidores iniciados. Útil para tests."""
    while _SERVERS:
        httpd, thread = _SERVERS.pop()
        try:
            httpd.shutdown()
            httpd.server_close()
        except Exception:
            pass
        try:
            thread.join(timeout=timeout)
        except Exception:
            pass


def is_provider_server_running(port: int | None = None) -> bool:
    """True si algún servidor registrado responde en /health.

    Si se pasa port, prueba ese puerto específico. Si no, prueba el puerto
    por defecto 8765 o cualquier puerto en _SERVERS.
    """
    ports_to_try = []
    if port is not None:
        ports_to_try.append(port)
    else:
        ports_to_try.append(int(os.environ.get("CYRA_PROVIDER_PORT", "8765")))
    for srv, _ in _SERVERS:
        srv_port = srv.server_address[1]
        if srv_port not in ports_to_try:
            ports_to_try.append(srv_port)
    for p in ports_to_try:
        try:
            import urllib.request
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{p}/health", timeout=1) as r:
                import json
                if json.loads(r.read().decode("utf-8")).get("ok") is True:
                    return True
        except Exception:
            continue
    return False


__all__ = ["start_provider_server", "is_provider_server_running"]
