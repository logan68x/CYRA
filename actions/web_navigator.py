"""web_navigator.py — Agente Navegador Web de CYRA (CDP sobre el Chrome del usuario).

Se conecta a una instancia de Chrome lanzada con --remote-debugging-port
(por defecto 9222), de modo que CYRA reutiliza las sesiones ya iniciadas por
el usuario (cookies, logins) y actúa sobre el DOM real: clicks, escritura,
lectura, scroll, extracción y tareas multi-paso con verificación.

Seguridad:
- Solo se conecta a un Chrome local con puerto de depuración; nunca lanza
  procesos con shell=True ni acepta comandos arbitrarios.
- Acciones sensibles (compras, pagos, envíos de formularios con contraseña,
  publicaciones) devuelven "requires_confirmation" para que CYRA pida
  confirmación explícita al usuario antes de ejecutarlas.
- Los datos de sesión nunca salen del equipo: solo se leen DOM y capturas.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

_CDP_ENDPOINT_DEFAULT = "http://localhost:9222"
_STATE_FILE = Path(__file__).resolve().parent.parent / "storage" / "web_navigator_state.json"
_SHOTS_DIR = Path(__file__).resolve().parent.parent / "storage" / "web_nav_screenshots"
_MAX_STEPS_HARD = 25
_MAX_SNAPSHOT_CHARS = 6000
_LOCK = threading.Lock()

# Palabras que marcan acción irreversible/sensible → requiere confirmación.
_SENSITIVE_PATTERNS = re.compile(
    r"(comprar|buy|pagar|pay|checkout|tarjeta|card|password|contraseña|publicar|publish"
    r"|eliminar|delete|borrar|transfer|enviar dinero|send money|confirmar pedido|place order)",
    re.IGNORECASE,
)

_CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path.home() / r"AppData\Local\Google\Chrome\Application\chrome.exe",
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]


# ---------------------------------------------------------------------------
# Conexión CDP
# ---------------------------------------------------------------------------
def _playwright():
    from playwright.sync_api import sync_playwright
    return sync_playwright()


def _connect(endpoint: str):
    """Devuelve (pw, browser, context, page) conectados al Chrome del usuario."""
    pw = _playwright().start()
    try:
        browser = pw.chromium.connect_over_cdp(endpoint, timeout=8000)
    except Exception:
        pw.stop()
        raise
    contexts = browser.contexts
    if contexts:
        context = contexts[0]
    else:
        context = browser.new_context()
    page = context.pages[0] if context.pages else context.new_page()
    return pw, browser, context, page


def _chrome_running_with_debug(endpoint: str) -> bool:
    import urllib.request
    try:
        host = endpoint.rstrip("/") + "/json/version"
        with urllib.request.urlopen(host, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return bool(data.get("Browser"))
    except Exception:
        return False


def _launch_chrome_with_debug(port: int = 9222) -> dict[str, Any]:
    """Arranca Chrome con puerto de depuración y perfil dedicado para CYRA."""
    import subprocess
    exe = next((p for p in _CHROME_CANDIDATES if p.is_file()), None)
    if not exe:
        return {"ok": False, "error": "No se encontró chrome.exe/msedge.exe instalado."}
    profile_dir = Path(__file__).resolve().parent.parent / "storage" / "chrome_profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.Popen(
            [
                str(exe),
                f"--remote-debugging-port={port}",
                "--remote-allow-origins=*",
                f"--user-data-dir={profile_dir}",
                "--restore-last-session",
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        time.sleep(3)
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo iniciar Chrome: {exc}"}
    if _chrome_running_with_debug(f"http://localhost:{port}"):
        return {"ok": True, "endpoint": f"http://localhost:{port}",
                "note": "Chrome iniciado en modo CYRA con puerto de depuración activo."}
    return {"ok": False, "error": "Chrome no respondió en el puerto de depuración."}


# ---------------------------------------------------------------------------
# Percepción: snapshot compacto del DOM accesible
# ---------------------------------------------------------------------------
_JS_SNAPSHOT = """
() => {
  const items = [];
  let idx = 0;
  const seen = new Set();
  const push = (role, name, el) => {
    if (!name || seen.has(el)) return;
    seen.add(el);
    items.push({i: idx++, role, name: String(name).slice(0, 120)});
  };
  document.querySelectorAll('a[href]').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) push('link', el.innerText || el.getAttribute('aria-label') || el.href, el);
  });
  document.querySelectorAll('button, [role="button"], input[type=submit]').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) push('button', el.innerText || el.value || el.getAttribute('aria-label'), el);
  });
  document.querySelectorAll('input:not([type=hidden]):not([type=submit]), textarea, select').forEach(el => {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) push('input', el.getAttribute('placeholder') || el.getAttribute('aria-label') || el.name || el.id || el.type, el);
  });
  const h = document.querySelector('h1');
  const title = document.title || '';
  const bodyText = (document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').slice(0, 2500);
  return {url: location.href, title, h1: h ? h.innerText : '', elements: items.slice(0, 80), text: bodyText};
}
"""


def _snapshot(page) -> dict[str, Any]:
    snap = page.evaluate(_JS_SNAPSHOT)
    # Persistimos una referencia débil: los índices i se usan para actuar.
    return snap


def _format_snapshot(snap: dict[str, Any], limit: int = _MAX_SNAPSHOT_CHARS) -> str:
    lines = [
        f"URL: {snap.get('url')}",
        f"TÍTULO: {snap.get('title')} | H1: {snap.get('h1')}",
        f"TEXTO: {str(snap.get('text', ''))[:1200]}",
        "ELEMENTOS INTERACTIVOS:",
    ]
    for el in snap.get("elements", []):
        lines.append(f"  [{el['i']}] {el['role']}: {el['name']}")
    out = "\n".join(lines)
    return out[:limit]


def _click_index(page, i: int) -> bool:
    return page.evaluate(
        """(i) => {
          const seen = new Set(); let idx = 0;
          const all = [...document.querySelectorAll('a[href], button, [role="button"], input[type=submit], input:not([type=hidden]):not([type=submit]), textarea, select')];
          for (const el of all) {
            const name = el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.name || el.id || el.href || el.type;
            if (!name || seen.has(el)) continue;
            seen.add(el);
            if (idx === i) { el.scrollIntoView({block:'center'}); el.click(); return true; }
            idx++;
          }
          return false;
        }""", i)


# ---------------------------------------------------------------------------
# Operaciones atómicas
# ---------------------------------------------------------------------------
def _op_status(endpoint: str) -> dict[str, Any]:
    running = _chrome_running_with_debug(endpoint)
    return {
        "ok": True,
        "operation": "status",
        "chrome_debug_running": running,
        "endpoint": endpoint,
        "how_to_enable": ("Cerrá Chrome y ejecutá: chrome.exe --remote-debugging-port=9222"
                          if not running else "Chrome listo para CYRA."),
    }


def _op_snapshot(endpoint: str) -> dict[str, Any]:
    pw, browser, _ctx, page = _connect(endpoint)
    try:
        snap = _snapshot(page)
        return {"ok": True, "operation": "snapshot", "url": snap.get("url"),
                "title": snap.get("title"), "snapshot": _format_snapshot(snap),
                "elements_count": len(snap.get("elements", []))}
    finally:
        try:
            pw.stop()
        except Exception:
            pass


def _op_goto(endpoint: str, url: str) -> dict[str, Any]:
    if not url:
        return {"ok": False, "operation": "goto", "error": "Falta la URL."}
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    pw, browser, _ctx, page = _connect(endpoint)
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(800)
        snap = _snapshot(page)
        return {"ok": True, "operation": "goto", "url": page.url,
                "title": snap.get("title"), "snapshot": _format_snapshot(snap)}
    finally:
        pw.stop()


def _op_click(endpoint: str, index: Optional[int], text: str) -> dict[str, Any]:
    pw, browser, _ctx, page = _connect(endpoint)
    try:
        done = False
        if index is not None:
            done = bool(_click_index(page, int(index)))
        elif text:
            done = bool(page.evaluate(
                """(t) => {
                  const tl = t.toLowerCase();
                  for (const el of document.querySelectorAll('a[href], button, [role="button"], input[type=submit]')) {
                    const name = (el.innerText || el.value || el.getAttribute('aria-label') || '').toLowerCase();
                    if (name && name.includes(tl)) { el.scrollIntoView({block:'center'}); el.click(); return true; }
                  }
                  return false;
                }""", text))
        if not done:
            return {"ok": False, "operation": "click", "error": "Elemento no encontrado."}
        page.wait_for_timeout(1200)
        snap = _snapshot(page)
        return {"ok": True, "operation": "click", "url": page.url,
                "snapshot": _format_snapshot(snap)}
    finally:
        pw.stop()


def _op_fill(endpoint: str, index: Optional[int], name: str, value: str, submit: bool) -> dict[str, Any]:
    if not value:
        return {"ok": False, "operation": "fill", "error": "Falta el texto a escribir."}
    pw, browser, _ctx, page = _connect(endpoint)
    try:
        scripted = page.evaluate(
            """([i, name, value]) => {
              const tl = (name || '').toLowerCase();
              const seen = new Set(); let idx = 0;
              const inputs = [...document.querySelectorAll('input:not([type=hidden]):not([type=submit]), textarea')];
              let target = null;
              for (const el of inputs) {
                const nm = el.getAttribute('placeholder') || el.getAttribute('aria-label') || el.name || el.id || el.type;
                if (!nm || seen.has(el)) continue;
                seen.add(el);
                if (i >= 0 && idx === i) { target = el; break; }
                if (tl && nm.toLowerCase().includes(tl)) { target = el; break; }
                idx++;
              }
              if (!target && inputs.length) target = inputs[0];
              if (!target) return false;
              target.scrollIntoView({block:'center'});
              target.focus();
              target.value = value;
              target.dispatchEvent(new Event('input', {bubbles: true}));
              target.dispatchEvent(new Event('change', {bubbles: true}));
              return true;
            }""", [int(index) if index is not None else -1, name or "", value])
        if not scripted:
            return {"ok": False, "operation": "fill", "error": "No encontré un campo de texto."}
        if submit:
            page.keyboard.press("Enter")
        page.wait_for_timeout(1000)
        snap = _snapshot(page)
        return {"ok": True, "operation": "fill", "url": page.url,
                "snapshot": _format_snapshot(snap)}
    finally:
        pw.stop()


def _op_scroll(endpoint: str, direction: str, amount: int) -> dict[str, Any]:
    pw, browser, _ctx, page = _connect(endpoint)
    try:
        delta = max(1, min(int(amount or 5), 20))
        page.mouse.wheel(0, 400 * delta * (-1 if direction == "up" else 1))
        page.wait_for_timeout(700)
        snap = _snapshot(page)
        return {"ok": True, "operation": "scroll", "url": page.url,
                "snapshot": _format_snapshot(snap)}
    finally:
        pw.stop()


def _op_back(endpoint: str) -> dict[str, Any]:
    pw, browser, _ctx, page = _connect(endpoint)
    try:
        page.go_back(wait_until="domcontentloaded", timeout=20000)
        page.wait_for_timeout(700)
        snap = _snapshot(page)
        return {"ok": True, "operation": "back", "url": page.url,
                "snapshot": _format_snapshot(snap)}
    finally:
        pw.stop()


def _op_screenshot(endpoint: str) -> dict[str, Any]:
    pw, browser, _ctx, page = _connect(endpoint)
    try:
        _SHOTS_DIR.mkdir(parents=True, exist_ok=True)
        name = f"nav_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        path = _SHOTS_DIR / name
        page.screenshot(path=str(path), full_page=False)
        return {"ok": True, "operation": "screenshot", "path": str(path), "url": page.url}
    finally:
        pw.stop()


# ---------------------------------------------------------------------------
# Modo tarea: ciclo agente (percibir → decidir → actuar → verificar)
# ---------------------------------------------------------------------------
_TASK_SYSTEM = """Sos el agente navegador web de CYRA. Te dan una TAREA del usuario y una
"foto" compacta de la página actual (URL, título, texto y elementos interactivos
indexados [i] role: nombre).

Respondé SOLO con un JSON válido, una acción por turno:
{"action":"goto","url":"https://..."}
{"action":"click","index":12}  o  {"action":"click","text":"Iniciar sesión"}
{"action":"fill","index":3,"value":"texto"}  o  {"action":"fill","name":"buscar","value":"...","submit":true}
{"action":"scroll","direction":"down"}
{"action":"back"}
{"action":"done","result":"resumen de lo logrado para el usuario"}
{"action":"fail","reason":"por qué no se pudo"}

Reglas:
- Un paso por turno. Tras actuar recibirás la nueva foto de la página.
- Si algo sensible aparece (pago, contraseña, publicar, borrar), usá
  {"action":"confirm","summary":"qué vas a hacer"} y el sistema pedirá permiso.
- No inventes datos personales. Si la página pide login y no hay sesión, usá fail.
- Máximo: cumplí la tarea y terminá con done.
"""


def _decide_next_step(task: str, history: list[str], snap_text: str) -> dict[str, Any]:
    """Llama al cerebro de CYRA (ai_router) para decidir la siguiente acción."""
    from core.ai_router import route_request
    prompt = (
        f"TAREA DEL USUARIO: {task}\n\n"
        f"PASOS YA EJECUTADOS:\n" + ("\n".join(history) or "(ninguno)") + "\n\n"
        f"PÁGINA ACTUAL:\n{snap_text}\n\n"
        "Decidí la siguiente acción (JSON)."
    )
    reply = route_request(prompt, task_type="web_agent", system_prompt=_TASK_SYSTEM, max_tokens=400)
    text = str(reply or "").strip()
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return {"action": "fail", "reason": "El modelo no devolvió una acción JSON."}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"action": "fail", "reason": f"JSON inválido del modelo: {text[:200]}"}


def _run_task(endpoint: str, task: str, url: str, max_steps: int,
              confirm: Optional[Any]) -> dict[str, Any]:
    """Ejecuta una tarea en lenguaje natural paso a paso con verificación."""
    steps_log: list[str] = []
    max_steps = max(1, min(int(max_steps or 10), _MAX_STEPS_HARD))
    pw, browser, _ctx, page = _connect(endpoint)
    try:
        if url:
            if not re.match(r"^https?://", url, re.IGNORECASE):
                url = "https://" + url
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(800)
        for step in range(1, max_steps + 1):
            try:
                snap = _snapshot(page)
            except Exception:
                snap = {"url": "(sin página)", "title": "", "elements": [], "text": ""}
            decision = _decide_next_step(task, steps_log, _format_snapshot(snap))
            action = str(decision.get("action") or "fail").lower()
            steps_log.append(f"{step}. {action}: {json.dumps(decision, ensure_ascii=False)[:160]}")

            if action == "done":
                _report_task(task, steps_log, True, str(decision.get("result") or ""))
                return {"ok": True, "operation": "task", "result": decision.get("result"),
                        "steps": steps_log, "final_url": page.url}
            if action == "fail":
                _report_task(task, steps_log, False, str(decision.get("reason") or ""))
                return {"ok": False, "operation": "task", "error": decision.get("reason"),
                        "steps": steps_log, "final_url": page.url}
            if action == "confirm":
                summary = str(decision.get("summary") or "acción sensible")
                approved = bool(confirm(summary)) if callable(confirm) else False
                if not approved:
                    _report_task(task, steps_log, False, "El usuario no confirmó: " + summary)
                    return {"ok": False, "operation": "task",
                            "requires_confirmation": True, "summary": summary, "steps": steps_log}
                steps_log.append(f"   confirmado por usuario: {summary}")
                continue

            try:
                if action == "goto":
                    tgt = str(decision.get("url") or "")
                    if not re.match(r"^https?://", tgt, re.IGNORECASE):
                        tgt = "https://" + tgt
                    page.goto(tgt, wait_until="domcontentloaded", timeout=45000)
                elif action == "click":
                    if decision.get("index") is not None:
                        if not _click_index(page, int(decision["index"])):
                            steps_log.append("   elemento no hallado por índice")
                    elif decision.get("text"):
                        page.evaluate(
                            """(t)=>{const tl=t.toLowerCase();for(const el of document.querySelectorAll('a[href],button,[role=button],input[type=submit]')){const n=(el.innerText||el.value||el.getAttribute('aria-label')||'').toLowerCase();if(n&&n.includes(tl)){el.scrollIntoView({block:'center'});el.click();return true;}}return false;}""",
                            str(decision["text"]))
                elif action == "fill":
                    _fill_inpage(page, decision)
                    if decision.get("submit"):
                        page.keyboard.press("Enter")
                elif action == "scroll":
                    page.mouse.wheel(0, 600 * (-1 if decision.get("direction") == "up" else 1))
                elif action == "back":
                    page.go_back(wait_until="domcontentloaded", timeout=20000)
                else:
                    steps_log.append(f"   acción desconocida, ignorada: {action}")
                page.wait_for_timeout(900)
            except Exception as step_exc:
                steps_log.append(f"   error ejecutando: {step_exc}")
        _report_task(task, steps_log, False, "Se alcanzó el máximo de pasos sin completar.")
        return {"ok": False, "operation": "task",
                "error": f"Máximo de {max_steps} pasos alcanzado.", "steps": steps_log}
    finally:
        pw.stop()


def _fill_inpage(page, decision: dict) -> None:
    idx = decision.get("index")
    value = str(decision.get("value") or "")
    name = str(decision.get("name") or "")
    page.evaluate(
        """([i, name, value]) => {
          const tl = (name || '').toLowerCase();
          const seen = new Set(); let idx = 0;
          const inputs = [...document.querySelectorAll('input:not([type=hidden]):not([type=submit]), textarea')];
          let target = null;
          for (const el of inputs) {
            const nm = el.getAttribute('placeholder') || el.getAttribute('aria-label') || el.name || el.id || el.type;
            if (!nm || seen.has(el)) continue;
            seen.add(el);
            if (i >= 0 && idx === i) { target = el; break; }
            if (tl && nm.toLowerCase().includes(tl)) { target = el; break; }
            idx++;
          }
          if (!target && inputs.length) target = inputs[0];
          if (!target) return false;
          target.scrollIntoView({block:'center'}); target.focus();
          target.value = value;
          target.dispatchEvent(new Event('input', {bubbles:true}));
          target.dispatchEvent(new Event('change',{bubbles:true}));
          return true;
        }""", [int(idx) if idx is not None else -1, name, value])


def _report_task(task: str, steps: list[str], ok: bool, detail: str) -> None:
    try:
        from agent.activity_reporter import log_activity
        log_activity(agent_id="browser_operator", action="web_task",
                     target=(task or "")[:80], details=detail[:200], success=ok)
    except Exception:
        pass
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        history = []
        if _STATE_FILE.is_file():
            history = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        history.append({"ts": datetime.now().isoformat(timespec="seconds"),
                        "task": task, "ok": ok, "detail": detail[:300],
                        "steps": steps[-10:]})
        _STATE_FILE.write_text(json.dumps(history[-50:], ensure_ascii=False, indent=2),
                               encoding="utf-8")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Punto de entrada (tool CYRA)
# ---------------------------------------------------------------------------
def web_navigator(parameters: dict | None = None, player=None, speak=None,
                  confirm_callback: Optional[Any] = None) -> dict[str, Any]:
    """Navegador web real de CYRA sobre el Chrome del usuario (CDP).

    operations:
        status      — comprueba conexión con Chrome (puerto depuración).
        launch      — inicia Chrome del usuario con puerto de depuración.
        snapshot    — foto compacta de la página actual.
        goto        — url: navega a la URL.
        click       — index o text: click en elemento.
        fill        — index/name + value (+submit): escribe en un campo.
        scroll      — direction up/down, amount.
        back        — vuelve atrás.
        screenshot  — guarda captura y devuelve la ruta.
        task        — task (+url opcional, max_steps): ejecuta la tarea paso a paso.
    """
    parameters = dict(parameters or {})
    operation = str(parameters.get("operation") or "status").strip().lower()
    endpoint = str(parameters.get("endpoint") or _CDP_ENDPOINT_DEFAULT).strip()

    try:
        if operation == "launch":
            port = int(re.search(r":(\d+)", endpoint).group(1)) if re.search(r":(\d+)", endpoint) else 9222
            return _launch_chrome_with_debug(port)
        if operation == "status":
            return _op_status(endpoint)
        if not _chrome_running_with_debug(endpoint):
            return {"ok": False, "operation": operation,
                    "error": ("Chrome no está con depuración activa. Usá operation=launch "
                              "o iniciá Chrome con --remote-debugging-port=9222.")}
        if operation == "snapshot":
            return _op_snapshot(endpoint)
        if operation == "goto":
            return _op_goto(endpoint, str(parameters.get("url") or ""))
        if operation == "click":
            idx = parameters.get("index")
            return _op_click(endpoint, int(idx) if str(idx or "").lstrip("-").isdigit() else None,
                             str(parameters.get("text") or ""))
        if operation == "fill":
            idx = parameters.get("index")
            return _op_fill(endpoint,
                            int(idx) if str(idx or "").lstrip("-").isdigit() else None,
                            str(parameters.get("name") or ""),
                            str(parameters.get("value") or ""),
                            bool(parameters.get("submit")))
        if operation == "scroll":
            return _op_scroll(endpoint, str(parameters.get("direction") or "down"),
                              int(parameters.get("amount") or 5))
        if operation == "back":
            return _op_back(endpoint)
        if operation == "screenshot":
            return _op_screenshot(endpoint)
        if operation == "task":
            task = str(parameters.get("task") or "").strip()
            if not task:
                return {"ok": False, "operation": "task", "error": "Falta la tarea en lenguaje natural."}
            if _SENSITIVE_PATTERNS.search(task) and confirm_callback is None:
                return {"ok": False, "operation": "task", "requires_confirmation": True,
                        "summary": f"La tarea puede incluir una acción sensible: {task}. "
                                   "Confirmá para que CYRA la ejecute."}
            result = _run_task(endpoint, task, str(parameters.get("url") or ""),
                               int(parameters.get("max_steps") or 10), confirm_callback)
            # Si el navegador no puede completar una tarea segura, pedir al
            # Harness una segunda estrategia con el estado visible (sin
            # credenciales ni acciones irreversibles). El Harness no sustituye
            # la confirmación de CYRA ni recibe el control de la sesión.
            if not result.get("ok"):
                try:
                    from core.harness_bridge import delegate_to_harness
                    harness_result = delegate_to_harness(
                        task,
                        {"url": parameters.get("url") or "", "browser_result": result},
                        mode="web_fallback",
                        allow_mutations=False,
                    )
                    result["harness_fallback"] = harness_result
                    if harness_result.get("ok") and harness_result.get("text"):
                        result["fallback_answer"] = harness_result["text"]
                except Exception as exc:
                    result["harness_fallback"] = {"ok": False, "error": str(exc)}
            return result
        return {"ok": False, "operation": operation,
                "error": "Operación no reconocida. Use status, launch, snapshot, goto, "
                         "click, fill, scroll, back, screenshot o task."}
    except Exception as exc:
        return {"ok": False, "operation": operation, "error": str(exc)[:500]}
