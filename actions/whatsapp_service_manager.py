# -*- coding: utf-8 -*-
"""actions/whatsapp_service_manager.py — Arranque automático del servicio de WhatsApp.

Levanta el servicio Node (`whatsapp-web.js`, puerto 4000) de forma automática y en
segundo plano, sin que el usuario tenga que abrir una terminal ni ejecutar nada.

Se activa cuando WhatsApp está habilitado en la configuración
(`config/cyra_config.json` → `whatsapp_enabled`). Si el servicio ya está corriendo,
no lo duplica.
"""
from __future__ import annotations

import base64
import io
import json
import os
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

import requests
from core.whatsapp_auth import service_headers

BASE_DIR = Path(__file__).resolve().parent.parent
SERVICE_DIR = BASE_DIR / "whatsapp_service"
SERVICE_URL = "http://localhost:4000"
PORT = 4000

_process: Optional[subprocess.Popen] = None
_lock = threading.Lock()


def _read_cyra_config() -> dict:
    path = BASE_DIR / "config" / "cyra_config.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def whatsapp_enabled() -> bool:
    """True si la opción de WhatsApp está activada en la configuración."""
    return bool(_read_cyra_config().get("whatsapp_enabled", False))


def should_start_whatsapp_service() -> bool:
    """El servicio debe arrancarse cuando WhatsApp está habilitado."""
    return whatsapp_enabled()


def _is_port_open(port: int = PORT, host: str = "127.0.0.1") -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex((host, port)) == 0
    except Exception:
        return False


def is_whatsapp_service_running() -> bool:
    """True si el servicio Node responde y está autenticado (ready)."""
    try:
        r = requests.get(f"{SERVICE_URL}/health", headers=service_headers(BASE_DIR), timeout=2)
        return r.status_code == 200 and bool(r.json().get("ready", False))
    except Exception:
        return False


def service_process_alive() -> bool:
    """True si el proceso Node fue lanzado por este manager y sigue vivo."""
    global _process
    return bool(_process) and _process.poll() is None


def _node_command() -> list[str]:
    bundled_node = SERVICE_DIR / "node.exe"
    executable = str(bundled_node) if bundled_node.exists() else "node"
    return [executable, str(SERVICE_DIR / "index.js")]


def _kill_port_process(port: int) -> None:
    """Mata cualquier proceso que esté ocupando el puerto dado en Windows."""
    if os.name != "nt":
        return
    try:
        script = (
            f"Get-NetTCPConnection -LocalPort {int(port)} -ErrorAction SilentlyContinue | "
            "Select-Object -ExpandProperty OwningProcess -Unique | "
            "ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            shell=False, capture_output=True, timeout=8,
        )
    except Exception:
        pass


def _kill_session_chrome(session_dir: Path) -> None:
    """Mata los procesos Chrome (headless) que siguen usando la carpeta de sesión.

    Al reiniciar el servicio con `force`, el proceso Node se mata pero su Chrome-hijo
    puede quedar huérfano usando el perfil de sesión (`whatsapp_service/session`).
    Ese Chrome huérfano provoca errores como "The browser is already running for
    <session>" y EBUSY al volver a arrancar, y puede corromper la sesión de WhatsApp.
    """
    if os.name != "nt":
        return
    target = str(session_dir).lower()
    try:
        safe_target = target.replace("'", "''")
        script = (
            f"$waSession = '{safe_target}'; "
            "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" -ErrorAction SilentlyContinue | "
            "Where-Object { $_.CommandLine -and $_.CommandLine.ToLower().Contains($waSession) } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            shell=False, capture_output=True, timeout=10,
        )
        # Chrome puede tardar un instante en liberar LevelDB/Crashpad.
        time.sleep(1.0)
    except Exception:
        pass


def _clean_stale_session_files(session_dir: Path) -> None:
    """Elimina marcadores de Chrome *stale* (sin tocar las credenciales de WhatsApp).

    Según qué marcadores queden, whatsapp-web.js puede creer que un navegador ya usa
    el perfil y degradar la sesión. Se eliminan solo archivos de control de Chrome,
    nunca la carpeta de credenciales (Default/IndexedDB, Local Storage, etc.).
    """
    if not session_dir.exists():
        return
    stale_names = {"lockfile", "DevToolsActivePort", "SingletonLock", "SingletonCookie",
                   "SingletonSocket", "CrashpadMetrics-active.pma"}
    for name in stale_names:
        p = session_dir / name
        try:
            if p.exists() and p.is_file():
                p.unlink()
        except Exception:
            pass
    # Singleton* sueltos dentro del perfil Default
    try:
        for f in (session_dir / "Default").glob("Singleton*"):
            try:
                if f.is_file():
                    f.unlink()
            except Exception:
                pass
    except Exception:
        pass
    # Limpiar Crashpad si quedaron archivos temporales
    try:
        crashpad_dir = session_dir / "Crashpad"
        if crashpad_dir.exists():
            for f in crashpad_dir.glob("*.pma"):
                try:
                    f.unlink()
                except Exception:
                    pass
    except Exception:
        pass


def start_whatsapp_service(wait: bool = True, force: bool = False) -> dict:
    """Arranca el servicio Node de WhatsApp en segundo plano (sin ventana).

    Con ``force=True`` libera el puerto y reinicia, para tomar el código más
    reciente del servicio (p. ej. nuevos endpoints).
    """
    global _process
    if force:
        try:
            if _process and _process.poll() is None:
                _process.terminate()
                _process.wait(timeout=2)
        except Exception:
            pass
        _process = None
        # Cerrar primero Node y después todos sus Chrome del perfil dedicado.
        _kill_port_process(PORT)
        time.sleep(0.75)
        _kill_session_chrome(SERVICE_DIR / "session")
        time.sleep(2.5)
        _clean_stale_session_files(SERVICE_DIR / "session")
    with _lock:
        if not force:
            if is_whatsapp_service_running():
                return {"ok": True, "running": True, "authenticated": True, "already": True}
            if _process and _process.poll() is None:
                return {"ok": True, "running": True, "authenticated": False, "already": True}

        if not (SERVICE_DIR / "index.js").exists():
            return {"ok": False, "error": f"No se encontró {SERVICE_DIR / 'index.js'}"}

        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 8)

        log_dir = SERVICE_DIR / "logs"
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        stdout_log = open(log_dir / "service.out.log", "ab")
        stderr_log = open(log_dir / "service.err.log", "ab")

        try:
            _process = subprocess.Popen(
                _node_command(),
                cwd=str(SERVICE_DIR),
                stdout=stdout_log,
                stderr=stderr_log,
                creationflags=creationflags,
            )
        except Exception as e:
            return {"ok": False, "error": f"No se pudo iniciar Node: {e}"}

    if wait:
        for _ in range(30):  # hasta ~15s
            time.sleep(0.5)
            if _is_port_open(PORT):
                break

    authenticated = is_whatsapp_service_running()
    return {
        "ok": True,
        "running": service_process_alive() or _is_port_open(PORT),
        "authenticated": authenticated,
        "url": SERVICE_URL,
    }


def ensure_whatsapp_service(player=None) -> dict:
    """Punto de entrada: arranca el servicio si WhatsApp está habilitado.

    No bloquea al llamador (internamente usa un hilo si hace falta esperar), y
    notifica vía `player` si el servicio necesita vincularse (QR).
    """
    if not should_start_whatsapp_service():
        return {"ok": True, "running": False, "reason": "whatsapp deshabilitado"}

    if is_whatsapp_service_running():
        return {"ok": True, "running": True, "authenticated": True}

    # No vinculado aún: reiniciar el servicio para que cargue el código más
    # reciente (endpoint /qr.png) y genere un QR fresco.
    result = start_whatsapp_service(wait=False, force=True)

    def _watch():
        try:
            for _ in range(30):
                if is_whatsapp_service_running():
                    break
                time.sleep(0.5)
            if not is_whatsapp_service_running() and player:
                try:
                    player.write_log(
                        "SYS: WhatsApp necesita vincularse. Andá a Ajustes → WhatsApp y escaneá el QR."
                    )
                except Exception:
                    pass
        except Exception:
            pass

    threading.Thread(target=_watch, daemon=True, name="CYRA-whatsapp-watch").start()
    return result


def _qr_matrix_to_svg(payload: str) -> str:
    """Genera un SVG inline compacto del QR usando solo el núcleo de `qrcode`.

    No usa `qrcode.image.pil` / `qrcode.image.svg` ni Pillow (que pueden faltar
    en builds empaquetados con PyInstaller). Se agrupan los módulos negros de cada
    fila en un `<path>` (pocos KB) para que el puente de pywebview pueda
    devolverlo sin truncarse y WebView2 lo renderice bien.
    """
    import qrcode
    from qrcode.constants import ERROR_CORRECT_M
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=1, border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    n = len(matrix)
    seg: list[str] = []
    for r, row in enumerate(matrix):
        c = 0
        while c < n:
            if row[c]:
                start = c
                while c < n and row[c]:
                    c += 1
                w = c - start
                seg.append("M%d,%dh%dv1h-%dz" % (start, r, w, w))
            else:
                c += 1
    path_d = "".join(seg)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" '
        f'shape-rendering="crispEdges" width="100%" height="100%">'
        f'<rect width="{n}" height="{n}" fill="#ffffff"/>'
        f'<path d="{path_d}" fill="#000000"/></svg>'
    )


def get_whatsapp_qr_png() -> str:
    """Devuelve el QR de vinculación como data URI PNG (vacío si no hay QR).

    PNG (≈600 bytes) + `img.src` es lo más fiable en WebView2. Si falta Pillow,
    cae al SVG inline compacto. El frontend detecta el formato por el prefijo.
    """
    try:
        r = requests.get(f"{SERVICE_URL}/qr", headers=service_headers(BASE_DIR), timeout=3)
        if r.status_code != 200:
            return ""
        data = r.json()
        qr_payload = data.get("qr")
        if not qr_payload or data.get("ready"):
            return ""
        try:
            import qrcode
            from qrcode.image.pil import PilImage
            from qrcode.constants import ERROR_CORRECT_M
            qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=10, border=2)
            qr.add_data(qr_payload)
            qr.make(fit=True)
            buf = io.BytesIO()
            qr.make_image(image_factory=PilImage).save(buf)
            return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        except Exception:
            return _qr_matrix_to_svg(qr_payload)
    except Exception:
        return ""


def get_whatsapp_qr_raw() -> str:
    """Devuelve el payload del QR crudo (para render externo), o ''."""
    try:
        r = requests.get(f"{SERVICE_URL}/qr", headers=service_headers(BASE_DIR), timeout=3)
        if r.status_code == 200:
            data = r.json()
            return str(data.get("qr") or "") if not data.get("ready") else ""
    except Exception:
        pass
    return ""


def stop_whatsapp_service() -> dict:
    """Detiene el proceso Node lanzado por este manager y libera el puerto."""
    global _process
    with _lock:
        if _process and _process.poll() is None:
            try:
                _process.terminate()
                _process.wait(timeout=2)
            except Exception:
                try:
                    _process.kill()
                except Exception:
                    pass
        _process = None
    return {"ok": True, "running": False}
