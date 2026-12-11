# -*- coding: utf-8 -*-
"""core/exterior_bridge.py — Fase 3: Salida exterior (A2A, voz tiempo real y politica web).

Conecta a CYRA con el ecosistema externo bajo control fail-closed:
  - Descubrimiento e invocacion estandar `a2aproject/A2A` (`/.well-known/agent.json`, `tasks/send`).
  - Deteccion segura de capacidades del pipeline de voz en tiempo real
    (`silero-vad`, `faster-whisper`, `kokoro`, `pipecat`, `livekit`, `edge_tts`, `vosk`).
  - Integracion de estado MCP (`core.mcp_client`) y validacion de URLs/sitios permitidos.
"""
from __future__ import annotations

import importlib.util
import ipaddress
import json
import logging
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

from core.mcp_client import _resolve_secret_value

_LOG = logging.getLogger("cyra.exterior_bridge")

BASE_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent.parent
)
A2A_CONFIG_PATH = BASE_DIR / "config" / "a2a_peers.json"


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def get_realtime_voice_capabilities() -> dict[str, Any]:
    """Informa motores locales y cloud disponibles para voz en tiempo real sin fallar."""
    caps = {
        "silero_vad": _has_module("silero_vad"),
        "faster_whisper": _has_module("faster_whisper"),
        "kokoro": _has_module("kokoro"),
        "pipecat": _has_module("pipecat"),
        "livekit": _has_module("livekit"),
        "vosk": _has_module("vosk"),
        "edge_tts": _has_module("edge_tts"),
        "sounddevice": _has_module("sounddevice"),
    }
    recommended_stt = "faster-whisper" if caps["faster_whisper"] else ("vosk" if caps["vosk"] else "cloud_live")
    recommended_tts = "kokoro" if caps["kokoro"] else ("edge_tts" if caps["edge_tts"] else "gemini_tts")
    return {
        "capabilities": caps,
        "recommended_stt": recommended_stt,
        "recommended_tts": recommended_tts,
        "barge_in_vad_ready": bool(caps["silero_vad"] or caps["vosk"]),
        "streaming_transport_ready": bool(caps["pipecat"] or caps["livekit"]),
    }


def check_external_url_policy(url: str, *, allow_localhost: bool = False) -> tuple[bool, str]:
    """Valida esquema y host evitando SSRF hacia metadatos o redes privadas no autorizadas."""
    raw = str(url or "").strip()
    if not raw:
        return False, "URL vacia."
    try:
        parsed = urllib.parse.urlparse(raw)
    except Exception:
        return False, "URL invalida."

    if parsed.scheme not in {"http", "https"}:
        return False, f"Esquema no permitido: {parsed.scheme}"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "Host faltante en URL."

    if host in {"localhost", "127.0.0.1", "::1"}:
        if allow_localhost:
            return True, "localhost permitido"
        return False, "Destino loopback bloqueado por politica externa."

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_link_local or ip.is_loopback or ip.is_multicast:
            return False, f"IP interna/reservada bloqueada ({host})."
    except ValueError:
        pass

    return True, "URL externa valida"


def load_a2a_peers(config_path: Optional[Path] = None) -> dict[str, dict[str, Any]]:
    """Carga pares A2A declarados en `config/a2a_peers.json`."""
    path = config_path or A2A_CONFIG_PATH
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    peers = data.get("a2aPeers") if isinstance(data, dict) else None
    if not isinstance(peers, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for pid, cfg in peers.items():
        if isinstance(cfg, dict):
            out[str(pid).strip()] = cfg
    return out


class A2AClient:
    """Cliente minimalista estandar `a2aproject/A2A` con confirmacion explicita."""

    def __init__(self, config_path: Optional[Path] = None, timeout: float = 12.0) -> None:
        self.config_path = config_path
        self.timeout = float(timeout)

    def list_peers(self) -> list[dict[str, Any]]:
        peers = load_a2a_peers(self.config_path)
        return [
            {
                "id": pid,
                "enabled": bool(cfg.get("enabled", False)),
                "endpoint": str(cfg.get("endpoint") or ""),
                "confirm_required": bool(cfg.get("confirm_required", True)),
                "description": str(cfg.get("description") or ""),
            }
            for pid, cfg in sorted(peers.items())
        ]

    def _headers(self, cfg: dict[str, Any]) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        raw_headers = cfg.get("headers") or {}
        if isinstance(raw_headers, dict):
            for k, v in raw_headers.items():
                headers[str(k)] = _resolve_secret_value(v)
        return headers

    def fetch_agent_card(self, peer_id: str) -> dict[str, Any]:
        peers = load_a2a_peers(self.config_path)
        cfg = peers.get(peer_id)
        if not cfg:
            return {"ok": False, "error": f"Peer A2A '{peer_id}' no configurado."}
        if not bool(cfg.get("enabled", False)):
            return {"ok": False, "error": f"Peer A2A '{peer_id}' deshabilitado."}
        endpoint = str(cfg.get("endpoint") or "").rstrip("/")
        allow_local = bool(cfg.get("allow_localhost", True))
        ok_url, reason = check_external_url_policy(endpoint, allow_localhost=allow_local)
        if not ok_url:
            return {"ok": False, "error": reason}
        card_url = f"{endpoint}/.well-known/agent.json"
        req = urllib.request.Request(card_url, headers=self._headers(cfg), method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read(256 * 1024).decode("utf-8", errors="replace")
                return {"ok": True, "card": json.loads(raw)}
        except Exception as exc:
            return {"ok": False, "error": f"Error leyendo Agent Card A2A: {exc}"}

    def send_task(
        self,
        peer_id: str,
        message: str,
        *,
        task_id: str = "task-1",
        confirm_human: bool = False,
    ) -> dict[str, Any]:
        peers = load_a2a_peers(self.config_path)
        cfg = peers.get(peer_id)
        if not cfg:
            return {"ok": False, "error": f"Peer A2A '{peer_id}' no configurado."}
        if not bool(cfg.get("enabled", False)):
            return {"ok": False, "error": f"Peer A2A '{peer_id}' deshabilitado."}
        if bool(cfg.get("confirm_required", True)) and not confirm_human:
            return {
                "ok": False,
                "confirmation_required": True,
                "error": f"El envio A2A a '{peer_id}' requiere confirmacion explicita humana.",
            }
        endpoint = str(cfg.get("endpoint") or "").rstrip("/")
        allow_local = bool(cfg.get("allow_localhost", True))
        ok_url, reason = check_external_url_policy(endpoint, allow_localhost=allow_local)
        if not ok_url:
            return {"ok": False, "error": reason}

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tasks/send",
            "params": {
                "id": str(task_id or "task-1"),
                "message": {"role": "user", "parts": [{"type": "text", "text": str(message or "")}]},
            },
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(cfg),
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read(512 * 1024).decode("utf-8", errors="replace")
                data = json.loads(raw)
                if "error" in data:
                    return {"ok": False, "error": data["error"]}
                return {"ok": True, "result": data.get("result")}
        except Exception as exc:
            return {"ok": False, "error": f"Error enviando tarea A2A: {exc}"}


def exterior_status(config_path: Optional[Path] = None) -> dict[str, Any]:
    """Resumen consolidado de conectividad exterior: MCP, A2A y voz en tiempo real."""
    from core.module_registry import list_mcp_servers, mcp_health

    a2a = A2AClient(config_path=config_path)
    return {
        "ok": True,
        "mcp": mcp_health(),
        "mcp_servers": list_mcp_servers(),
        "a2a_peers": a2a.list_peers(),
        "voice_pipeline": get_realtime_voice_capabilities(),
    }
