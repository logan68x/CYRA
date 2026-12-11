"""Detección básica y no invasiva de componentes opcionales de CYRA.

Sólo utiliza la biblioteca estándar de Python. No descarga, instala ni modifica
programas; produce el inventario que utilizarán el instalador y el dashboard.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any


_CONFIG = Path(__file__).resolve().parent / "install_requirements.json"


def _expanded(path: str) -> Path:
    return Path(os.path.expandvars(path))


def _command(name: str) -> dict[str, Any]:
    path = shutil.which(name)
    return {"available": bool(path), "path": path or ""}


def _path_candidates(paths: list[str]) -> dict[str, Any]:
    denied = False
    for item in paths:
        path = _expanded(item)
        try:
            if path.exists():
                return {"available": True, "path": str(path)}
        except (OSError, PermissionError):
            denied = True
    result = {"available": False, "path": ""}
    if denied:
        result["reason"] = "Windows no permitió comprobar una de las ubicaciones."
    return result


def _http(url: str) -> dict[str, Any]:
    try:
        with urllib.request.urlopen(url, timeout=0.8) as response:
            return {"available": response.status == 200, "url": url}
    except Exception:
        return {"available": False, "url": url}


def _ollama_models() -> dict[str, Any]:
    executable = shutil.which("ollama")
    if not executable:
        return {"available": False, "count": 0, "models": [], "reason": "Ollama no instalado"}
    try:
        completed = subprocess.run(
            [executable, "list"], capture_output=True, text=True, timeout=4, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        lines = [line.strip() for line in completed.stdout.splitlines()[1:] if line.strip()]
        models = [line.split()[0] for line in lines if line.split()]
        return {"available": bool(models), "count": len(models), "models": models}
    except Exception:
        return {"available": False, "count": 0, "models": []}


def _comfyui_models() -> dict[str, Any]:
    url = "http://127.0.0.1:8188/object_info"
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            info = json.loads(response.read().decode("utf-8"))
        names: set[str] = set()
        for node_name in ("CheckpointLoaderSimple", "UNETLoader", "VAELoader", "CLIPLoader"):
            required = info.get(node_name, {}).get("input", {}).get("required", {})
            for field in required.values():
                if isinstance(field, list) and field and isinstance(field[0], list):
                    names.update(str(item) for item in field[0] if item)
        return {"available": bool(names), "count": len(names), "models": sorted(names)}
    except Exception:
        return {"available": False, "count": 0, "models": []}


def _detect(detector: str) -> dict[str, Any]:
    if detector == "embedded_python":
        return {
            "available": True,
            "bundled": bool(getattr(sys, "frozen", False)),
            "mode": "bundled" if getattr(sys, "frozen", False) else "development",
        }
    if detector == "webview2":
        return _path_candidates([
            r"%ProgramFiles(x86)%\Microsoft\EdgeWebView\Application",
            r"%ProgramFiles%\Microsoft\EdgeWebView\Application",
            r"%LOCALAPPDATA%\Microsoft\EdgeWebView\Application",
        ])
    if detector == "obsidian":
        command = _command("Obsidian")
        return command if command["available"] else _path_candidates([
            r"%LOCALAPPDATA%\Programs\Obsidian\Obsidian.exe",
            r"%ProgramFiles%\Obsidian\Obsidian.exe",
        ])
    if detector == "filmora":
        return _path_candidates([
            r"%ProgramFiles%\Wondershare\Filmora\Wondershare Filmora.exe",
            r"%ProgramFiles%\Wondershare\Wondershare Filmora\Wondershare Filmora.exe",
            r"%ProgramFiles(x86)%\Wondershare\Filmora\Wondershare Filmora.exe",
        ])
    if detector == "ollama_models":
        return _ollama_models()
    if detector == "comfyui_models":
        return _comfyui_models()
    if detector.startswith("command:"):
        return _command(detector.split(":", 1)[1])
    if detector.startswith("http:"):
        return _http(detector.split(":", 1)[1])
    return {"available": False, "reason": "Detector no reconocido"}


def scan_requirements() -> dict[str, Any]:
    catalog = json.loads(_CONFIG.read_text(encoding="utf-8"))
    results = []
    for component in catalog.get("components", []):
        item = dict(component)
        detection = _detect(str(item.get("detector", "")))
        item["detection"] = detection
        item["status"] = "ready" if detection.get("available") else ("required" if item.get("required") else "optional")
        results.append(item)

    required_missing = [item["id"] for item in results if item.get("required") and not item["detection"].get("available")]
    return {
        "ok": True,
        "title": catalog.get("title", "Requisitos de CYRA"),
        "policy": catalog.get("policy", {}),
        "components": results,
        "required_missing": required_missing,
        "can_continue": not required_missing,
    }
