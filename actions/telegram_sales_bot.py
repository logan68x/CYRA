# -*- coding: utf-8 -*-
"""
telegram_sales_bot.py — Bot Comercial de Telegram para Atencion de Ventas.
Funciona de manera independiente al bot de control personal de CYRA usando su propio token.
Configuracion (config/api_keys.json):
    "telegram_sales_bot_token": "<token comercial de @BotFather>"
"""

import os
import json
import time
import threading
import ssl
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

API_FILE = BASE_DIR / "config" / "api_keys.json"
API_BASE = "https://api.telegram.org/bot{token}/{method}"

from core.telegram_runtime import build_telegram_ssl_context, redact_bot_token
from sales_agent.sales_orchestrator import process_sales_message

_SSL_CTX = build_telegram_ssl_context()


def _get_ssl_context() -> ssl.SSLContext:
    if os.environ.get("CYRA_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE"):
        return build_telegram_ssl_context()
    return _SSL_CTX

_started = False
_started_lock = threading.Lock()


def _load_config():
    cfg = {}
    if API_FILE.exists():
        try:
            data = json.loads(API_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
        except Exception:
            pass
    try:
        from core.config_registry import get_registry

        reg = get_registry()
        if not str(cfg.get("telegram_sales_bot_token") or "").strip():
            val = reg.get_secret("telegram_sales_bot_token") or reg.get("telegram_sales_bot_token")
            if val:
                cfg["telegram_sales_bot_token"] = str(val).strip()
    except Exception:
        pass
    return cfg


def _get_token():
    return (_load_config().get("telegram_sales_bot_token") or "").strip()


def _api_call(token, method, params=None, timeout=65):
    url = API_BASE.format(token=token, method=method)
    data = urllib.parse.urlencode(params or {}).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_get_ssl_context()) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "description": redact_bot_token(str(e), token)}


def _send_message(token, chat_id, text):
    if not text:
        text = "..."
    # Telegram limita a 4096 caracteres
    chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
    for chunk in chunks:
        _api_call(token, "sendMessage", {
            "chat_id": chat_id,
            "text": chunk,
            "parse_mode": "Markdown"
        }, timeout=20)


def _poll_loop(token):
    print("[Telegram Sales Bot] Bot comercial de ventas iniciado. Escuchando clientes...")
    offset = 0
    while True:
        try:
            res = _api_call(token, "getUpdates", {
                "offset": offset,
                "timeout": 30,
                "allowed_updates": json.dumps(["message"])
            }, timeout=40)

            if res.get("ok"):
                for update in res.get("result", []):
                    offset = max(offset, update["update_id"] + 1)
                    msg = update.get("message")
                    if not msg or "text" not in msg:
                        continue

                    chat_id = msg["chat"]["id"]
                    user_text = msg["text"].strip()
                    user_name = msg.get("from", {}).get("first_name", "Cliente")

                    # Enviar typing action
                    _api_call(token, "sendChatAction", {"chat_id": chat_id, "action": "typing"}, timeout=5)

                    # Procesar con el Orquestador Multi-Agente de Ventas
                    reply = process_sales_message(client_id=str(chat_id), message_text=user_text, client_name=user_name)

                    _send_message(token, chat_id, reply)

        except Exception as e:
            print(f"[Telegram Sales Bot] Error en loop: {e}")
            time.sleep(5)


def start_telegram_sales_bot():
    """Arranca el bot comercial de Telegram en un hilo daemon si hay token configurado."""
    global _started
    with _started_lock:
        if _started:
            return True
        token = _get_token()
        if not token:
            print("[Telegram Sales Bot] No hay 'telegram_sales_bot_token' configurado en config/api_keys.json.")
            return False

        t = threading.Thread(target=_poll_loop, args=(token,), daemon=True, name="TelegramSalesBot")
        t.start()
        _started = True
        return True
