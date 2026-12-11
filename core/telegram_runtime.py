"""In-process adapter to the desktop tool executor, never a second executor."""
from __future__ import annotations
import asyncio
import copy
import contextvars
import os
import ssl
import threading
import weakref
from contextlib import contextmanager
from concurrent.futures import TimeoutError
from pathlib import Path
from types import SimpleNamespace


def build_telegram_ssl_context(ca_bundle: str | None = None) -> ssl.SSLContext:
    """Create a verified TLS context for Telegram API requests with optional custom CA."""
    ctx = ssl.create_default_context()
    bundle = (
        ca_bundle
        or os.environ.get("CYRA_CA_BUNDLE")
        or os.environ.get("SSL_CERT_FILE")
        or ""
    ).strip()
    if bundle and Path(bundle).is_file():
        ctx.load_verify_locations(cafile=bundle)
    elif ctx.cert_store_stats().get("x509_ca", 0) == 0:
        try:
            import certifi

            ctx.load_verify_locations(cafile=certifi.where())
        except Exception:
            pass
    return ctx


def redact_bot_token(text: str, token: str) -> str:
    """Mask Telegram bot token if an exception or URL string includes it."""
    value = str(text or "")
    tok = str(token or "").strip()
    if tok:
        value = value.replace(tok, "***")
    return value

_owner = None
_declarations = None
_lock = threading.RLock()
_request = contextvars.ContextVar('telegram_tool_request', default=None)


def current_request():
    return _request.get()


@contextmanager
def request_scope(question):
    marker = _request.set(str(question))
    try:
        yield
    finally:
        _request.reset(marker)


def register(owner, declarations):
    global _owner, _declarations
    with _lock:
        _owner = weakref.ref(owner)
        _declarations = declarations


def catalog():
    from core.user_service import telegram_owner
    if not telegram_owner():
        return []
    with _lock:
        owner = _owner() if _owner else None
        provider = _declarations
    if owner is None or provider is None:
        return []
    return copy.deepcopy(provider())


def execute(name, args, question, call_id='', timeout=120):
    from core.user_service import telegram_owner
    if not telegram_owner():
        return {'error': 'Las órdenes de la PC requieren el chat privado del propietario autorizado.'}
    if not isinstance(args, dict):
        return {'error': 'Los parámetros de la herramienta no son válidos.'}
    with _lock:
        owner = _owner() if _owner else None
    if owner is None:
        return {'error': 'El ejecutor de CYRA no está conectado. Iniciá o reiniciá CYRA en la PC.'}
    loop = getattr(owner, '_loop', None)
    if loop is None or not loop.is_running():
        return {'error': 'CYRA todavía no tiene activo su ejecutor. Esperá a que termine de iniciar.'}
    if name not in {item.get('name') for item in catalog()}:
        return {'error': 'La herramienta solicitada no está registrada en esta instancia de CYRA.'}
    try:
        if asyncio.get_running_loop() is loop:
            return {'error': 'No se puede bloquear el hilo principal de CYRA para una orden remota.'}
    except RuntimeError:
        pass

    async def run():
        marker = _request.set(str(question))
        try:
            result = await owner._execute_tool(SimpleNamespace(name=name, args=args, id=call_id or None))
            payload = getattr(result, 'response', None)
            return payload if isinstance(payload, dict) else {'error': 'El ejecutor no devolvió un resultado verificable.'}
        finally:
            _request.reset(marker)

    future = asyncio.run_coroutine_threadsafe(run(), loop)
    try:
        return future.result(timeout=timeout)
    except TimeoutError:
        # A blocking side effect may already have started. Do not retry/cancel it.
        return {'pending': True, 'result': 'La herramienta sigue en ejecución. Todavía no puedo confirmar que haya terminado; no repetí la orden.'}
    except Exception:
        return {'error': 'El ejecutor informó un fallo. No repetí la orden automáticamente.'}
