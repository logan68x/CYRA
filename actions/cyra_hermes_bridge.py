"""Local bidirectional bridge so Hermes can ask CYRA for work and status."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_server = None
_lock = threading.Lock()


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        return

    def _reply(self, status: int, payload: dict):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in {"/health", "/api/status"}:
            self._reply(200, {"ok": True, "service": "cyra-hermes-bridge", "direction": "bidirectional"})
        elif self.path == "/api/comfyui/status":
            try:
                from actions.comfyui_bridge import comfyui_status
                self._reply(200, comfyui_status())
            except Exception as exc:
                self._reply(500, {"ok": False, "error": str(exc)})
        else:
            self._reply(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        if self.path == "/api/comfyui/generate":
            try:
                length = min(int(self.headers.get("Content-Length") or 0), 1_000_000)
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                prompt = str(payload.get("prompt") or "").strip()
                if not prompt:
                    self._reply(400, {"ok": False, "error": "prompt_required"})
                    return
                from actions.comfyui_bridge import generate_image
                result = generate_image(
                    prompt,
                    str(payload.get("aspect_ratio") or "1:1"),
                    int(payload.get("count") or 1),
                    wait=bool(payload.get("wait", True)),
                )
                self._reply(200 if result.get("ok") else 409, result)
            except Exception as exc:
                self._reply(500, {"ok": False, "error": str(exc)})
            return
        if self.path not in {"/api/cyra/query", "/api/query"}:
            self._reply(404, {"ok": False, "error": "not_found"})
            return
        try:
            length = min(int(self.headers.get("Content-Length") or 0), 1_000_000)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            question = str(payload.get("query") or payload.get("question") or "").strip()
            if not question:
                self._reply(400, {"ok": False, "error": "query_required"})
                return
            from core.ai_router import route_request
            answer = route_request(
                question, task_type="reasoning",
                system_prompt="Respondé como CYRA a una consulta delegada por Hermes. No ejecutes acciones externas ni compartas secretos.",
            )
            self._reply(200, {"ok": True, "response": answer, "source": "cyra"})
        except Exception as exc:
            self._reply(500, {"ok": False, "error": str(exc)})


def start_cyra_hermes_bridge(host: str = "127.0.0.1", port: int = 9120) -> dict:
    global _server
    with _lock:
        if _server is not None:
            return {"ok": True, "already_running": True, "url": f"http://{host}:{port}"}
        try:
            _server = ThreadingHTTPServer((host, port), _Handler)
            threading.Thread(target=_server.serve_forever, daemon=True, name="cyra-hermes-bridge").start()
            return {"ok": True, "url": f"http://{host}:{port}"}
        except Exception as exc:
            _server = None
            return {"ok": False, "error": str(exc)}
