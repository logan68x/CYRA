"""
actions/hermes3d_service.py — Gestor y controlador de servicio de Hermes3D para CYRA.

Inicia y gestiona automáticamente:
1. El Gateway Adapter de agentes (WebSocket en ws://localhost:18789).
2. El servidor de renderizado 3D de Next.js / Three.js (en http://localhost:3000).
3. La configuración predeterminada para que conecte de forma transparente y sin wizards manuales.
"""
from __future__ import annotations

import os
import sys
import json
import time
import socket
import subprocess
import threading
import urllib.request
import urllib.error
import webbrowser
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
HERMES3D_DIR = BASE_DIR / "Hermes3D"
CONFIG_FILE = BASE_DIR / "config" / "cyra_config.json"

_gateway_process: Optional[subprocess.Popen] = None
_web_process: Optional[subprocess.Popen] = None
_process_lock = threading.Lock()

_DEFAULT_WEB_PORT = 3000
_DEFAULT_GATEWAY_PORT = 18789


def hermes3d_enabled() -> bool:
    """Indica si el mapa 3D de agentes está habilitado en la configuración.

    El mapa 3D (Hermes3D) fue retirado del sistema hasta poder mejorarlo. Mientras
    este flag esté en False, ni la herramienta ni la interfaz podrán levantarlo.
    """
    try:
        cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return bool(cfg.get("hermes3d_enabled", False))
    except Exception:
        return False


def _ensure_hermes3d_settings() -> Path:
    """Pre-configura el archivo de conexión de Hermes3D para conectar al Gateway local automáticamente."""
    hermes_dir = Path.home() / ".hermes" / "hermes3d"
    hermes_dir.mkdir(parents=True, exist_ok=True)
    settings_file = hermes_dir / "settings.json"
    
    settings_data = {
        "gateway": {
            "url": f"ws://localhost:{_DEFAULT_GATEWAY_PORT}",
            "token": "",
            "adapterType": "demo"
        },
        "onboarding": {
            "completed": True
        }
    }
    
    try:
        settings_file.write_text(json.dumps(settings_data, indent=2), encoding="utf-8")
    except Exception as exc:
        print(f"[Hermes3D] No se pudo escribir settings.json: {exc}")
        
    return settings_file


def _is_port_open(port: int, host: str = "127.0.0.1") -> bool:
    """Verifica si un puerto local está abierto y respondiendo."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.6)
        return s.connect_ex((host, port)) == 0


def is_hermes3d_running(web_port: int = _DEFAULT_WEB_PORT, gateway_port: int = _DEFAULT_GATEWAY_PORT) -> bool:
    """Comprueba si ambos servicios (Gateway y Servidor Web 3D) están activos."""
    return _is_port_open(web_port) and _is_port_open(gateway_port)


def start_hermes3d_server(
    web_port: int = _DEFAULT_WEB_PORT,
    gateway_port: int = _DEFAULT_GATEWAY_PORT,
    dev_mode: bool = False
) -> dict:
    """
    Inicia el Gateway y el servidor Web 3D de Hermes3D en segundo plano.
    """
    global _gateway_process, _web_process

    if not hermes3d_enabled():
        # Kill switch: retirado del sistema hasta poder mejorarlo.
        stop_hermes3d_server()
        return {
            "ok": False,
            "disabled": True,
            "message": "El mapa 3D de agentes está desactivado temporalmente.",
        }
    
    with _process_lock:
        _ensure_hermes3d_settings()

        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 8)

        # 1. Iniciar Gateway Adapter (ws://localhost:18789)
        if not _is_port_open(gateway_port):
            adapter_script = HERMES3D_DIR / "server" / "demo-gateway-adapter.js"
            if adapter_script.exists():
                env_gw = dict(os.environ)
                env_gw["DEMO_ADAPTER_PORT"] = str(gateway_port)
                try:
                    _gateway_process = subprocess.Popen(
                        ["node", str(adapter_script)],
                        cwd=str(HERMES3D_DIR),
                        env=env_gw,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=creationflags,
                    )
                except Exception as e:
                    print(f"[Hermes3D] Error al iniciar Gateway Adapter: {e}")

        # 2. Iniciar Servidor Web Next.js en modo producción ultra-rápido (http://localhost:3000)
        if not _is_port_open(web_port):
            server_script = HERMES3D_DIR / "server" / "index.js"
            if server_script.exists():
                env_web = dict(os.environ)
                env_web["PORT"] = str(web_port)
                env_web["NODE_ENV"] = "production" if not dev_mode else "development"
                cmd_web = ["node", str(server_script)]
                if dev_mode or not (HERMES3D_DIR / ".next").exists():
                    cmd_web.append("--dev")
                try:
                    _web_process = subprocess.Popen(
                        cmd_web,
                        cwd=str(HERMES3D_DIR),
                        env=env_web,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=creationflags,
                    )
                except Exception as e:
                    print(f"[Hermes3D] Error al iniciar Servidor Web: {e}")

        # Esperar hasta que ambos puertos respondan
        for _ in range(16):
            time.sleep(0.5)
            if _is_port_open(web_port) and _is_port_open(gateway_port):
                break

        url = f"http://localhost:{web_port}/office"
        return {
            "ok": True,
            "running": True,
            "url": url,
            "web_port": web_port,
            "gateway_port": gateway_port,
            "message": "Servidores de Hermes3D y Gateway de agentes activos."
        }


def _kill_port_process(port: int) -> None:
    """Mata cualquier proceso que esté ocupando el puerto dado en Windows."""
    if os.name != "nt":
        return
    try:
        cmd = f'powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort {port} -ErrorAction SilentlyContinue | Select-Object -ExpandProperty OwningProcess | ForEach-Object {{ Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }}"'
        subprocess.run(cmd, shell=True, capture_output=True, timeout=5)
    except Exception:
        pass


def stop_hermes3d_server() -> dict:
    """Detiene los procesos locales de Hermes3D y Gateway liberando los puertos."""
    global _gateway_process, _web_process
    with _process_lock:
        for proc in (_gateway_process, _web_process):
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        _gateway_process = None
        _web_process = None
        
        # Limpieza forzosa de puertos en Windows
        _kill_port_process(_DEFAULT_WEB_PORT)
        _kill_port_process(_DEFAULT_GATEWAY_PORT)
        
        return {"ok": True, "message": "Procesos de Hermes3D detenidos y puertos liberados."}


def get_hermes3d_url(path: str = "/office", port: int = _DEFAULT_WEB_PORT) -> str:
    """Devuelve la URL completa de la oficina o mapa 3D."""
    clean_path = ("/" + path.lstrip("/")) if path else "/office"
    return f"http://localhost:{port}{clean_path}"


def open_hermes3d_in_browser(path: str = "/office", port: int = _DEFAULT_WEB_PORT) -> dict:
    """Asegura que los servidores estén activos y abre la vista 3D en el navegador."""
    if not hermes3d_enabled():
        return {
            "ok": False,
            "disabled": True,
            "message": "El mapa 3D de agentes está desactivado temporalmente.",
        }
    status = start_hermes3d_server(web_port=port)
    url = get_hermes3d_url(path=path, port=port)
    if status.get("ok"):
        try:
            webbrowser.open(url)
        except Exception as exc:
            return {"ok": False, "error": f"No se pudo abrir el navegador: {exc}", "url": url}
    return {"ok": status.get("ok", False), "url": url, "status": status}
