# -*- coding: utf-8 -*-
"""
core/logger.py — Logging centralizado y registro de errores/apagados de CYRA.

Escribe logs a:
- config/cyra_runtime.log: log de eventos de tiempo real.
- config/cyra_errors.log: log detallado de excepciones no controladas y eventos de apagado.
- logs/cyra.log: log rotativo estándar.
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path


_ROOT = Path(__file__).resolve().parent.parent
_CONFIG_DIR = _ROOT / "config"
_LOGS_DIR = _ROOT / "logs"
_RUNTIME_LOG = _CONFIG_DIR / "cyra_runtime.log"
_ERRORS_LOG = _CONFIG_DIR / "cyra_errors.log"
_LOG_FILE = _LOGS_DIR / "cyra.log"
_MAX_BYTES = 5 * 1024 * 1024  # 5 MB por archivo
_BACKUPS = 3

_FORMATO = "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s"
_DATE_FMT = "%Y-%m-%d %H:%M:%S"

_initialized = False
_lock = threading.Lock()


def _ensure_dirs() -> None:
    _CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _LOGS_DIR.mkdir(parents=True, exist_ok=True)


def log_runtime(message: str) -> None:
    """Escribe una línea en cyra_runtime.log con timestamp."""
    try:
        _ensure_dirs()
        line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {message}\n"
        with _lock, open(_RUNTIME_LOG, "a", encoding="utf-8", errors="replace") as f:
            f.write(line)
    except Exception:
        pass


def log_error(title: str, exc: BaseException | None = None, details: str = "") -> None:
    """Registra una excepción o error crítico en cyra_errors.log y cyra_runtime.log."""
    try:
        _ensure_dirs()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        thread_name = threading.current_thread().name
        lines = [
            f"══════════════════════════════════════════════════════════════════════",
            f"[{now_str}] ERROR: {title} (Hilo: {thread_name})",
        ]
        if details:
            lines.append(f"Detalles: {details}")
        if exc is not None:
            tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            lines.append(f"Traceback:\n{tb.strip()}")
        lines.append("══════════════════════════════════════════════════════════════════════\n")
        block = "\n".join(lines) + "\n"

        with _lock, open(_ERRORS_LOG, "a", encoding="utf-8", errors="replace") as f:
            f.write(block)

        # También avisar en runtime.log de forma resumida
        short_err = f" [ERROR] {title}: {exc}" if exc else f" [ERROR] {title}"
        log_runtime(short_err)
        print(f"[CYRA ERROR] {title}: {exc if exc else details}", file=sys.stderr)
    except Exception:
        pass


def log_shutdown(reason: str, stack: bool = True) -> None:
    """Registra cualquier motivo de apagado o cierre con su stack trace para diagnóstico."""
    try:
        _ensure_dirs()
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        thread_name = threading.current_thread().name
        lines = [
            f"──────────────────────────────────────────────────────────────────────",
            f"[{now_str}] EVENTO DE APAGADO: {reason} (Hilo: {thread_name})",
        ]
        if stack:
            caller_tb = "".join(traceback.format_stack())
            lines.append(f"Pila de ejecución:\n{caller_tb.strip()}")
        lines.append("──────────────────────────────────────────────────────────────────────\n")
        block = "\n".join(lines) + "\n"

        with _lock, open(_ERRORS_LOG, "a", encoding="utf-8", errors="replace") as f:
            f.write(block)

        log_runtime(f"SYS: Apagado registrado — {reason}")
    except Exception:
        pass


def _sys_excepthook(exc_type, exc_value, exc_traceback):
    """Manejador global de excepciones no capturadas en el hilo principal."""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    log_error("Excepción no controlada en MainThread", exc_value)
    sys.__excepthook__(exc_type, exc_value, exc_traceback)


def _threading_excepthook(args):
    """Manejador global de excepciones no capturadas en hilos secundarios."""
    if issubclass(args.exc_type, KeyboardInterrupt):
        return
    log_error(f"Excepción no controlada en hilo '{args.thread.name}'", args.exc_value)


def setup_global_exception_hooks(loop=None, ui=None) -> None:
    """Instala hooks globales para interceptar y registrar cualquier crash o excepción."""
    sys.excepthook = _sys_excepthook
    if hasattr(threading, "excepthook"):
        threading.excepthook = _threading_excepthook

    if loop is not None:
        def _async_exc_handler(l, context):
            msg = context.get("message", "Error asíncrono no controlado")
            exc = context.get("exception")
            log_error(f"AsyncIO Exception: {msg}", exc=exc, details=str(context))
        loop.set_exception_handler(_async_exc_handler)


def _setup_logging() -> None:
    """Configura el sistema de logging estándar una sola vez."""
    global _initialized
    if _initialized:
        return

    _ensure_dirs()
    root_logger = logging.getLogger()
    root_logger.handlers.clear()

    formatter = logging.Formatter(_FORMATO, datefmt=_DATE_FMT)

    try:
        file_handler = logging.handlers.RotatingFileHandler(
            filename=str(_LOG_FILE),
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUPS,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.setLevel(logging.DEBUG)
        root_logger.addHandler(file_handler)
    except Exception as e:
        print(f"[CYRA][Logger] No se pudo crear el archivo de log: {e}", file=sys.stderr)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.WARNING)
    root_logger.addHandler(console_handler)

    root_logger.setLevel(logging.DEBUG)

    for noisy in ("urllib3", "websockets", "httpx", "httpcore", "asyncio",
                  "google.api_core", "grpc", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _initialized = True


def get_logger(name: str) -> logging.Logger:
    """Devuelve un logger configurado con el nombre dado."""
    _setup_logging()
    return logging.getLogger(name)


_setup_logging()
setup_global_exception_hooks()
