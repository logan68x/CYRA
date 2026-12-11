"""Login externo de CYRA usando el navegador del sistema.

Igual que la conexión de Gmail/Calendar: se abre el navegador por defecto del
usuario, este inicia sesión con Google / GitHub / correo, y el navegador le
devuelve la sesión a la app mediante un pequeño servidor HTTP local.

Ventajas:
  - El login se hace en un navegador real (Chrome/Edge/Brave), donde
    signInWithPopup/redirect de Firebase funciona sin restricciones.
  - `localhost` ya es un dominio autorizado por defecto en Firebase.
  - La app de escritorio (pywebview) solo espera el resultado.

Flujo:
  1. start_auth_login(provider, on_success) levanta un servidor en
     http://localhost:<puerto> y abre el navegador en esa URL.
  2. La página (assets/auth_browser.html) hace el login con Firebase y
     crea/lee el documento del usuario en Firestore.
  3. La página envía el resultado (POST /callback) al servidor local.
  4. El servidor llama on_success(user) y muestra "puedes cerrar esta pestaña".
"""
from __future__ import annotations

import json
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def _assets_dir() -> Path:
    p = Path(__file__).resolve().parent.parent / "assets"
    if p.exists():
        return p
    if getattr(sys, "frozen", False):
        exe_p = Path(sys.executable).parent / "_internal" / "assets"
        if exe_p.exists():
            return exe_p
        base = getattr(sys, "_MEIPASS", None)
        if base:
            return Path(base) / "assets"
    return p


ASSETS_DIR = _assets_dir()

# Servidor activo (solo uno a la vez).
_server: ThreadingHTTPServer | None = None
_server_thread: threading.Thread | None = None

# Estado del login para que la app lo consulte (polling fiable JS->Python).
#   status: "idle" | "pending" | "success" | "error"
_auth_state: dict = {"status": "idle", "error": ""}

# Nonce aleatorio por intento de login, para impedir CSRF en /callback.
_auth_nonce: str = ""


def get_auth_status() -> dict:
    """Devuelve el estado actual del login por navegador."""
    return dict(_auth_state)


def _make_handler(provider: str, on_success, on_error=None, firebase_config=None):
    auth_page = (ASSETS_DIR / "auth_browser.html").read_text(encoding="utf-8")
    auth_page = auth_page.replace(
        "__CYRA_FIREBASE_CONFIG__",
        json.dumps(firebase_config or {}, ensure_ascii=False),
    )
    auth_page = auth_page.replace(
        "__CYRA_AUTH_NONCE__",
        json.dumps(_auth_nonce, ensure_ascii=False),
    )

    class _Handler(BaseHTTPRequestHandler):
        # Silenciar logs en consola.
        def log_message(self, *args, **kwargs):
            pass

        def _send(self, code: int, body: str, content_type: str = "text/html; charset=utf-8"):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            # Cualquier GET devuelve la página de autenticación.
            self._send(200, auth_page)

        def do_POST(self):
            if not self.path.startswith("/callback"):
                self._send(404, "not found")
                return
            # CSRF: rechazar orígenes no locales y exigir el nonce del intento.
            origin = self.headers.get("Origin") or self.headers.get("Referer") or ""
            if origin and not (origin.startswith("http://localhost:") or origin.startswith("http://127.0.0.1:")):
                self._send(403, json.dumps({"ok": False, "error": "Origen no autorizado."}),
                           "application/json")
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                data = json.loads(raw)
            except Exception as e:
                self._send(400, json.dumps({"ok": False, "error": str(e)}),
                           "application/json")
                return
            if not isinstance(data, dict) or not secrets.compare_digest(
                str(data.get("nonce") or ""), _auth_nonce
            ):
                self._send(403, json.dumps({"ok": False, "error": "Petición no autorizada."}),
                           "application/json")
                return
            # Validar la estructura mínima antes de entregar la sesión.
            if not data.get("error"):
                uid = str(data.get("uid") or "").strip()
                if not uid:
                    self._send(400, json.dumps({"ok": False, "error": "Datos de cuenta inválidos."}),
                               "application/json")
                    return
                from config.plans import normalize_plan
                data["plan"] = normalize_plan(str(data.get("plan") or "Free"))

            # El navegador puede reportar un error (login fallido) o un usuario.
            if data.get("error"):
                _auth_state["status"] = "error"
                _auth_state["error"] = str(data.get("error"))
                try:
                    if on_error:
                        on_error(str(data.get("error")))
                except Exception:
                    pass
                self._send(200, json.dumps({"ok": True}), "application/json")
                threading.Timer(1.0, stop_auth_login).start()
                return

            # Notificar a la app (guardar sesión + navegar).
            ok = True
            err = ""
            try:
                if on_success:
                    on_success(data)
            except Exception as e:
                ok = False
                err = str(e)

            if ok:
                _auth_state["status"] = "success"
                _auth_state["error"] = ""
            else:
                _auth_state["status"] = "error"
                _auth_state["error"] = err

            self._send(200, json.dumps({"ok": ok, "error": err}), "application/json")
            # Apagar el servidor poco después de responder.
            threading.Timer(1.0, stop_auth_login).start()

    return _Handler


def start_auth_login(provider: str, on_success, on_error=None) -> dict:
    """Levanta el servidor local y abre el navegador para iniciar sesión.

    provider: "google" | "github"
    on_success: callback(user_dict) que se llama al recibir la sesión.
    on_error: callback(mensaje) que se llama si el login falla en el navegador.
    """
    global _server, _server_thread
    # Si ya había uno corriendo, apagarlo.
    stop_auth_login()

    from config.auth_config import load_auth_config, validate_auth_config

    firebase_config = load_auth_config()
    configured, config_error = validate_auth_config(firebase_config)
    if not configured:
        _auth_state["status"] = "error"
        _auth_state["error"] = config_error
        if on_error:
            try:
                on_error(config_error)
            except Exception:
                pass
        return {"ok": False, "error": config_error, "requires_configuration": True}

    # Reiniciar estado a "pendiente" y generar un nonce fresco para este intento.
    global _auth_nonce
    _auth_nonce = secrets.token_urlsafe(32)
    _auth_state["status"] = "pending"
    _auth_state["error"] = ""

    try:
        handler = _make_handler(provider, on_success, on_error, firebase_config)
        # Puerto 0 => el sistema elige uno libre.
        _server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        port = _server.server_address[1]

        _server_thread = threading.Thread(
            target=_server.serve_forever, daemon=True
        )
        _server_thread.start()

        # localhost (no 127.0.0.1) porque es el dominio autorizado por defecto.
        url = f"http://localhost:{port}/?provider={provider}"
        webbrowser.open(url)
        return {"ok": True, "port": port, "url": url}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def stop_auth_login():
    """Detiene el servidor local si está activo."""
    global _server, _server_thread
    if _server is not None:
        try:
            _server.shutdown()
            _server.server_close()
        except Exception:
            pass
        _server = None
        _server_thread = None
