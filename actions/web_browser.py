# -*- coding: utf-8 -*-
"""
actions/web_browser.py — Navegación web real para CYRA (Playwright + Chromium).

Permite a CYRA:
  - visitar sitios (operation=goto/open)
  - leer su contenido y listar elementos accionables (operation=read)
  - hacer clic en enlaces/botones (operation=click, por selector/texto/índice)
  - rellenar campos de formularios (operation=fill)
  - presionar teclas (operation=press), volver/avanzar/recargar (back/forward/reload)

Usa un worker persistente (un único hilo) con un perfil persistente en
storage/web_browser_profile. Así la página, las cookies y la sesión se
conservan entre llamadas, permitiendo flujos multi-paso (abrir → leer →
hacer clic → leer el resultado). Corre headless.
"""

from __future__ import annotations

import queue
import re
import threading
from pathlib import Path

_BASE_DIR = Path(__file__).resolve().parent.parent
_PROFILE_DIR = _BASE_DIR / "storage" / "web_browser_profile"
_MAX_TEXT = 6000
_MAX_ITEMS = 60
_DEFAULT_TIMEOUT_MS = 45000  # sitios de noticias pesados + arranque en frío de Chromium

_worker = None
_worker_lock = threading.Lock()
_request_queue: "queue.Queue | None" = None


def _ensure_worker() -> None:
    """Arranca (una sola vez) el hilo que mantiene vivo el navegador."""
    global _worker, _request_queue
    with _worker_lock:
        if _worker is not None and _worker.is_alive():
            return
        _request_queue = queue.Queue()
        _worker = threading.Thread(target=_worker_loop, name="cyra-web-browser", daemon=True)
        _worker.start()


def _worker_loop() -> None:
    """Ejecuta todas las operaciones de navegación en un único hilo (Playwright sync)."""
    from playwright.sync_api import sync_playwright

    p = sync_playwright().start()
    _PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    context = p.chromium.launch_persistent_context(
        str(_PROFILE_DIR),
        headless=True,
        viewport={"width": 1280, "height": 900},
        locale="es-ES",
        args=["--no-sandbox", "--disable-dev-shm-usage"],
    )
    page = context.pages[0] if context.pages else context.new_page()
    page.set_default_timeout(30000)
    try:
        while True:
            item = _request_queue.get()
            if item is None:
                break
            operation, parameters, reply_q = item
            try:
                reply_q.put(_run_operation(page, operation, parameters))
            except Exception as exc:  # noqa: BLE001
                reply_q.put(f"Error de navegación: {exc}")
    finally:
        try:
            context.close()
        except Exception:
            pass
        try:
            p.stop()
        except Exception:
            pass


def _summary(page) -> dict:
    """Devuelve URL, título, texto visible y elementos accionables de la página."""
    try:
        title = page.title()
    except Exception:
        title = ""
    try:
        url = page.url
    except Exception:
        url = ""
    try:
        body_text = page.inner_text("body")
    except Exception:
        body_text = ""
    items = _collect_items(page)
    return {
        "url": url,
        "title": title,
        "text": (body_text or "").strip()[:_MAX_TEXT],
        "items": items,
        "item_count": len(items),
    }


def _collect_items(page) -> list[dict]:
    """Lista enlaces, botones e inputs con un índice corto para hacer clic."""
    items: list[dict] = []
    try:
        for el in page.locator("a[href]").all():
            try:
                txt = (el.inner_text() or "").strip()
                href = el.get_attribute("href") or ""
            except Exception:
                continue
            if txt or href:
                items.append({"tag": "link", "text": txt[:120], "href": href[:300]})
    except Exception:
        pass
    try:
        for el in page.locator("button, input[type=submit], [role=button]").all():
            try:
                txt = (
                    el.inner_text()
                    or el.get_attribute("value")
                    or el.get_attribute("aria-label")
                    or ""
                ).strip()
            except Exception:
                continue
            if txt:
                items.append({"tag": "button", "text": txt[:120]})
    except Exception:
        pass
    try:
        for el in page.locator("input, textarea, select").all():
            try:
                ph = (
                    el.get_attribute("placeholder")
                    or el.get_attribute("name")
                    or el.get_attribute("aria-label")
                    or ""
                )
            except Exception:
                continue
            if ph:
                items.append({"tag": "input", "text": str(ph)[:120]})
    except Exception:
        pass

    seen: set = set()
    uniq: list[dict] = []
    for it in items:
        key = (it["tag"], it["text"])
        if key in seen:
            continue
        seen.add(key)
        it["index"] = len(uniq)
        uniq.append(it)
        if len(uniq) >= _MAX_ITEMS:
            break
    return uniq


def _click(page, selector: str, text: str, index, timeout: int) -> str:
    if selector:
        try:
            page.locator(selector).first.click(timeout=timeout)
            return f"Clic realizado en '{selector}'."
        except Exception as e:
            return f"No se pudo hacer clic en '{selector}': {e}"
    if text:
        for loc in (
            page.get_by_role("link", name=text),
            page.get_by_role("button", name=text),
            page.get_by_text(text, exact=False),
        ):
            try:
                if loc.count() > 0:
                    loc.first.click(timeout=timeout)
                    return f"Clic realizado en '{text}'."
            except Exception:
                continue
        return f"No se encontró un elemento clicable con el texto '{text}'."
    if index is not None:
        try:
            idx = int(index)
        except (TypeError, ValueError):
            return "El índice de clic no es un número válido."
        items = _collect_items(page)
        if idx < 0 or idx >= len(items):
            return f"Índice {idx} fuera de rango (hay {len(items)} elementos)."
        it = items[idx]
        if it["tag"] == "link" and it.get("href"):
            try:
                page.locator(f'a[href="{it["href"]}"]').first.click(timeout=timeout)
                return f"Clic realizado en el enlace #{idx} ('{it['text']}')."
            except Exception as e:
                return f"Error al hacer clic en el enlace #{idx}: {e}"
        return _click(page, "", it["text"], None, timeout)
    return "Indicá 'selector', 'text' o 'index' para hacer clic."


def _fill(page, selector: str, text: str, value: str, timeout: int) -> str:
    target = selector or text
    if not target:
        return "Indicá 'selector' o 'text' (placeholder/name) del campo a rellenar."
    locator = None
    if selector:
        locator = page.locator(selector)
    else:
        try:
            locator = page.get_by_placeholder(text) or page.locator(f"[name='{text}']")
        except Exception:
            locator = page.get_by_placeholder(text)
    if locator is None or locator.count() == 0:
        return f"No se encontró el campo '{target}'."
    try:
        locator.first.fill(value, timeout=timeout)
        return f"Campo '{target}' rellenado."
    except Exception as e:
        return f"Error al rellenar '{target}': {e}"


def _format_summary(label: str, s: dict, limit: int = _MAX_TEXT) -> str:
    items = "\n".join(f"  [{i['index']}] ({i['tag']}) {i['text']}" for i in s["items"])
    return (
        f"{label}: {s['title']}\n"
        f"URL: {s['url']}\n\n"
        f"Texto:\n{s['text'][:limit]}\n\n"
        f"Elementos accionables ({s['item_count']}):\n{items}"
    )


def _run_operation(page, operation: str, parameters: dict) -> str:
    url = str(parameters.get("url") or "").strip()
    text = str(parameters.get("text") or "").strip()
    selector = str(parameters.get("selector") or "").strip()
    value = str(parameters.get("value") or "").strip()
    index = parameters.get("index")
    try:
        timeout = int(parameters.get("timeout_ms") or _DEFAULT_TIMEOUT_MS)
    except (TypeError, ValueError):
        timeout = _DEFAULT_TIMEOUT_MS
    key = str(parameters.get("key") or "Enter").strip()

    if operation in {"goto", "open", "navigate"}:
        if not url:
            return "Error: falta 'url' para navegar."
        if not re.match(r"^https?://", url, re.IGNORECASE):
            url = "https://" + url
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        except Exception as e:
            # Un reintento con 'commit' (no esperar recursos pesados del sitio)
            try:
                response = page.goto(url, wait_until="commit", timeout=timeout)
                page.wait_for_timeout(2500)
            except Exception:
                return f"No se pudo abrir '{url}': {e}"
        status = getattr(response, "status", None) if response is not None else None
        page.wait_for_timeout(800)
        summary = _format_summary("Página abierta", _summary(page))
        if status and status >= 400:
            return (
                f"Aviso: '{url}' respondió HTTP {status} (posible ruta inválida). "
                "No adivines rutas: usá 'read' y luego 'click' con el texto del enlace "
                "de la sección pedida (por ejemplo 'Ovación').\n\n" + summary
            )
        return summary

    if operation == "read":
        return _format_summary("Página actual", _summary(page))

    if operation == "click":
        result = _click(page, selector, text, index, timeout)
        page.wait_for_timeout(800)
        return result + "\n\n" + _format_summary("Estado tras el clic", _summary(page), limit=2000)

    if operation in {"fill", "type"}:
        if value == "":
            return "Error: falta 'value' (el texto a escribir)."
        return _fill(page, selector, text, value, timeout)

    if operation == "press":
        try:
            page.keyboard.press(key)
            return f"Tecla '{key}' presionada."
        except Exception as e:
            return f"Error al presionar '{key}': {e}"

    if operation == "back":
        try:
            page.go_back(wait_until="domcontentloaded", timeout=timeout)
        except Exception as e:
            return f"No se pudo volver atrás: {e}"
        return _format_summary("Volvió atrás", _summary(page), limit=300)

    if operation == "forward":
        try:
            page.go_forward(wait_until="domcontentloaded", timeout=timeout)
        except Exception as e:
            return f"No se pudo avanzar: {e}"
        return _format_summary("Avanzó", _summary(page), limit=300)

    if operation == "reload":
        try:
            page.reload(wait_until="domcontentloaded", timeout=timeout)
        except Exception as e:
            return f"No se pudo recargar: {e}"
        return _format_summary("Recargada", _summary(page), limit=300)

    if operation == "screenshot":
        out = str(parameters.get("path") or "") or str(_BASE_DIR / "storage" / "web_browser_screenshot.png")
        try:
            page.screenshot(path=out, full_page=False)
            return f"Captura guardada en: {out}"
        except Exception as e:
            return f"Error al capturar pantalla: {e}"

    if operation == "close":
        try:
            page.goto("about:blank")
        except Exception:
            pass
        return "Navegador reiniciado a página en blanco (cookies y sesión se conservan)."

    return (
        "Operación no reconocida. Usá: goto/open, read, click, fill/type, "
        "press, back, forward, reload, screenshot, close."
    )


def web_browser(parameters: dict | None = None, player=None) -> str:
    """Ejecuta una operación de navegación web. Devuelve texto legible para CYRA."""
    parameters = dict(parameters or {})
    operation = str(parameters.get("operation") or "read").strip().lower()
    try:
        timeout = int(parameters.get("timeout_ms") or _DEFAULT_TIMEOUT_MS)
    except (TypeError, ValueError):
        timeout = _DEFAULT_TIMEOUT_MS

    _ensure_worker()
    reply_q: "queue.Queue" = queue.Queue()
    _request_queue.put((operation, parameters, reply_q))
    try:
        return reply_q.get(timeout=timeout + 45)
    except queue.Empty:
        return "La operación de navegación excedió el tiempo de espera."


if __name__ == "__main__":
    print(web_browser({"operation": "goto", "url": "https://example.com"}))
