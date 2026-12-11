"""Compañero móvil local y reducido de CYRA, sin servicios cloud obligatorios."""
from __future__ import annotations

import json
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlparse


ROOT = Path(__file__).resolve().parent.parent / "mobile"
PORT = 9130
_server: ThreadingHTTPServer | None = None
_thread: threading.Thread | None = None
_token = ""
_pair_code = ""
_callback: Callable[[str], object] | None = None

# Respuestas recientes de CYRA, para que el teléfono pueda mostrarlas.
_replies: list[dict] = []
_reply_seq = 0
_replies_lock = threading.Lock()


def notify_reply(text: str) -> None:
    """Registra la última respuesta de CYRA para que el teléfono pueda leerla."""
    global _reply_seq
    text = str(text or "").strip()
    if not text:
        return
    with _replies_lock:
        _reply_seq += 1
        _replies.append({"seq": _reply_seq, "text": text[:8000]})
        if len(_replies) > 50:
            del _replies[: len(_replies) - 50]


def _local_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return str(sock.getsockname()[0])
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:
        return

    def _json(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _authorized(self) -> bool:
        query = parse_qs(urlparse(self.path).query)
        supplied = str(self.headers.get("X-CYRA-Token") or (query.get("token") or [""])[0])
        return bool(_token) and secrets.compare_digest(supplied, _token)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            return self._json({"ok": True, "connected": True, "name": "CYRA Desktop"} if self._authorized() else {"ok": False, "error": "pairing_required"}, 200 if self._authorized() else 401)
        if parsed.path == "/api/replies":
            if not self._authorized():
                return self._json({"ok": False, "error": "pairing_required"}, 401)
            after = 0
            try:
                after = int((parse_qs(parsed.query).get("after") or ["0"])[0])
            except (TypeError, ValueError):
                after = 0
            with _replies_lock:
                new = [r for r in _replies if r["seq"] > after]
                last_seq = _reply_seq
            return self._json({"ok": True, "replies": new, "last_seq": last_seq})
        relative = "index.html" if parsed.path in {"/", "/mobile", "/mobile/"} else parsed.path.lstrip("/")
        path = (ROOT / relative).resolve()
        if ROOT.resolve() not in path.parents and path != ROOT.resolve():
            self.send_error(403); return
        if not path.is_file():
            self.send_error(404); return
        mime = "text/html; charset=utf-8" if path.suffix == ".html" else "application/javascript; charset=utf-8" if path.suffix == ".js" else "application/manifest+json" if path.suffix == ".json" else "application/octet-stream"
        data = path.read_bytes()
        self.send_response(200); self.send_header("Content-Type", mime); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/api/command":
            self.send_error(404); return
        if not self._authorized():
            self._json({"ok": False, "error": "pairing_required"}, 401); return
        try:
            length = min(int(self.headers.get("Content-Length") or 0), 32768)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            text = str(payload.get("text") or "").strip()[:4000]
            if not text:
                raise ValueError("empty_command")
            if _callback:
                _callback(f"[CYRA MOBILE · dispositivo vinculado] {text}")
            self._json({"ok": True, "accepted": True})
        except Exception as exc:
            self._json({"ok": False, "error": str(exc)}, 400)


def start_mobile_companion(callback: Callable[[str], object] | None = None) -> dict:
    global _server, _thread, _token, _pair_code, _callback
    _callback = callback or _callback
    if _server:
        return mobile_companion_status()
    _token = secrets.token_urlsafe(24)
    _pair_code = f"{secrets.randbelow(1_000_000):06d}"
    try:
        _server = ThreadingHTTPServer(("0.0.0.0", PORT), _Handler)
        _thread = threading.Thread(target=_server.serve_forever, daemon=True, name="CYRA-Mobile")
        _thread.start()
        return mobile_companion_status()
    except Exception as exc:
        _server = None
        return {"ok": False, "error": str(exc)}


def mobile_companion_status() -> dict:
    ip = _local_ip()
    return {
        "ok": True, "running": _server is not None, "url": f"http://{ip}:{PORT}/",
        "pair_code": _pair_code, "token": _token, "scope": "same_lan", "cloud_required": False,
    }


def mobile_companion_pair_url() -> str:
    """URL con token pre-cargado: escanear el QR la abre ya vinculada en el teléfono."""
    return f"{mobile_companion_status().get('url', '')}?token={_token}"


def mobile_companion_qr_svg() -> str:
    """SVG del QR de descarga/vinculación (data URI), sin dependencias de imagen."""
    try:
        import qrcode
        from qrcode.constants import ERROR_CORRECT_M
        from qrcode.image.svg import SvgPathImage
        qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=10, border=2)
        qr.add_data(mobile_companion_pair_url())
        qr.make(fit=True)
        import io, base64
        buf = io.BytesIO()
        qr.make_image(image_factory=SvgPathImage).save(buf)
        return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return ""

