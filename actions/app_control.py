"""app_control.py - Close, kill, focus, minimize, maximize, restore and list applications."""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

try:
    from actions.open_app import _normalize, _ALIASES  # type: ignore
except Exception:
    _ALIASES = {}
    def _normalize(s: str) -> str:
        return (s or "").lower().strip()

_TITLE_HINTS: dict = {
    "code":      ["visual studio code", "vs code"],
    "winword":   ["word", "microsoft word", "documento", "document"],
    "excel":     ["excel", "microsoft excel"],
    "powerpnt":  ["powerpoint", "microsoft powerpoint"],
    "msedge":    ["edge", "microsoft edge"],
    "chrome":    ["chrome", "google chrome"],
    "brave":     ["brave"],
    "firefox":   ["firefox", "mozilla"],
    "spotify":   ["spotify"],
    "discord":   ["discord"],
    "telegram":  ["telegram"],
    "whatsapp":  ["whatsapp"],
    "explorer":  ["file explorer", "explorador"],
    "notepad":   ["notepad", "bloc de notas"],
    "calc":      ["calculator", "calculadora"],
    "mspaint":   ["paint"],
}


def _resolve_target(raw: str) -> tuple[str, str]:
    name = _normalize(raw)
    target = _ALIASES.get(name, name)
    stem = Path(target).stem if target else name
    if ":" in stem:
        stem = stem.split(":", 1)[0]
    return name, stem.lower()


def _enum_windows() -> list[tuple]:
    """Return [(hwnd, title)] for all visible top-level windows with a title."""
    import ctypes, ctypes.wintypes
    user32 = ctypes.windll.user32
    results = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)

    def _cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if title:
            results.append((hwnd, title))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return results


def _find_hwnds_for(app_name: str) -> list[tuple[int, str]]:
    """Return [(hwnd, title)] matching the user-spoken app name."""
    name, exe_stem = _resolve_target(app_name)
    hints = _TITLE_HINTS.get(exe_stem, [])
    matches = []
    for hwnd, title in _enum_windows():
        tl = title.lower()
        if (name and name in tl) or (exe_stem and exe_stem in tl):
            matches.append((hwnd, title))
            continue
        for hint in hints:
            if hint in tl:
                matches.append((hwnd, title))
                break
    return matches


def _get_window_title(hwnd: int) -> str:
    import ctypes
    user32 = ctypes.windll.user32
    length = user32.GetWindowTextLengthW(hwnd)
    if length == 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def _sw_minimize(hwnd: int) -> None:
    """Minimize a window by hwnd — no focus change needed."""
    import ctypes
    ctypes.windll.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE


def _sw_maximize(hwnd: int) -> None:
    """Maximize a window by hwnd."""
    import ctypes
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE first
        time.sleep(0.05)
    user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE


def _sw_restore(hwnd: int) -> None:
    import ctypes
    ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE


def _bring_to_front(hwnd: int) -> None:
    """Bring a window to the foreground reliably."""
    import ctypes
    user32 = ctypes.windll.user32

    # Restore if minimized
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
        time.sleep(0.1)

    # Attach thread input to allow SetForegroundWindow
    fg = user32.GetForegroundWindow()
    fg_tid = user32.GetWindowThreadProcessId(fg, None)
    tgt_tid = user32.GetWindowThreadProcessId(hwnd, None)
    attached = False
    if fg_tid != tgt_tid:
        user32.AttachThreadInput(fg_tid, tgt_tid, True)
        attached = True

    # Alt key trick to bypass Windows focus lock
    user32.keybd_event(0x12, 0, 0, 0)   # VK_MENU down
    user32.keybd_event(0x12, 0, 2, 0)   # VK_MENU up
    time.sleep(0.05)

    user32.SetForegroundWindow(hwnd)
    user32.BringWindowToTop(hwnd)
    try:
        user32.SwitchToThisWindow(hwnd, True)
    except Exception:
        pass

    if attached:
        user32.AttachThreadInput(fg_tid, tgt_tid, False)


def _is_running_by_name(exe_name: str) -> bool:
    try:
        import psutil
        target = exe_name.lower()
        if not target.endswith(".exe"):
            target += ".exe"
        for p in psutil.process_iter(["name"]):
            if (p.info.get("name") or "").lower() == target:
                return True
    except Exception:
        pass
    return False


def _close_app_by_name(exe_stem: str, force: bool = False) -> bool:
    name = exe_stem if exe_stem.lower().endswith(".exe") else exe_stem + ".exe"
    flags = "/F /T" if force else "/T"
    try:
        r = subprocess.run(f'taskkill /IM "{name}" {flags}', shell=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode == 0:
            return True
    except Exception:
        pass
    try:
        import psutil
        target = exe_stem.lower()
        killed = 0
        for p in psutil.process_iter(["name", "pid"]):
            pn = (p.info.get("name") or "").lower()
            pn_stem = pn[:-4] if pn.endswith(".exe") else pn
            if pn_stem == target or target in pn_stem:
                try:
                    p.kill() if force else p.terminate()
                    killed += 1
                except Exception:
                    pass
        return killed > 0
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────────────────────

def app_control(parameters: dict, response=None, player=None, hint_hwnd=None) -> str:
    """Control a running application: close, kill, focus, minimize, maximize, restore, list."""
    action   = (parameters or {}).get("action", "").lower().strip()
    app_name = (parameters or {}).get("app_name", "") or ""

    def _log(msg):
        if player and hasattr(player, "write_log"):
            try: player.write_log(msg)
            except Exception: pass

    # ── list ──────────────────────────────────────────────────────────────────
    if action in ("list", "running"):
        wins = _enum_windows()
        if not wins:
            return "No encontré ventanas visibles."
        titles = [t for _, t in wins if "CYRA" not in t.lower()][:20]
        return "Ventanas abiertas: " + ", ".join(titles)

    if not action:
        return "Necesito indicar una acción para controlar la ventana."

    # ── switch_window (no app name) ───────────────────────────────────────────
    if action in ("switch_window", "alt_tab", "cambiar_ventana"):
        if hint_hwnd:
            try:
                import ctypes
                user32 = ctypes.windll.user32
                if user32.IsWindow(hint_hwnd):
                    _bring_to_front(hint_hwnd)
                    return "Cambié a la ventana indicada."
            except Exception:
                pass
        import pyautogui
        pyautogui.hotkey('alt', 'tab')
        time.sleep(0.3)
        return "Cambié de ventana."

    # ── minimize / maximize / fullscreen without app name ────────────────────
    if not app_name.strip() and action in (
        "minimize", "minimizar", "maximize", "maximizar",
        "fullscreen", "pantalla_completa", "full_screen",
        "exit_fullscreen", "salir_pantalla_completa", "unfullscreen"
    ):
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = hint_hwnd if (hint_hwnd and user32.IsWindow(hint_hwnd)) else None
        print(f"[app_control] {action} hint_hwnd={hint_hwnd} valid={bool(hwnd)}")

        if action in ("minimize", "minimizar"):
            if hwnd:
                _sw_minimize(hwnd)
            else:
                import pyautogui; pyautogui.hotkey('win', 'down')
            return "Ventana activa minimizada."

        elif action in ("maximize", "maximizar"):
            if hwnd:
                _sw_maximize(hwnd)
            else:
                import pyautogui; pyautogui.hotkey('win', 'up')
            return "Ventana activa maximizada."

        elif action in ("fullscreen", "pantalla_completa", "full_screen",
                        "exit_fullscreen", "salir_pantalla_completa", "unfullscreen"):
            if hwnd:
                _bring_to_front(hwnd)
                time.sleep(0.15)
            import pyautogui; pyautogui.press('f11')
            return "Pantalla completa alternada."

    # ── actions that need an app name ─────────────────────────────────────────
    if not app_name.strip():
        return "Necesito el nombre de la aplicación."

    _name, exe_stem = _resolve_target(app_name)
    matches = _find_hwnds_for(app_name)

    # ── close / kill ──────────────────────────────────────────────────────────
    if action in ("close", "quit", "exit"):
        if not matches and not _is_running_by_name(exe_stem):
            return f"'{app_name}' no está en ejecución."
        ok = _close_app_by_name(exe_stem, force=False)
        if not ok:
            _close_app_by_name(exe_stem, force=True)
        _log(f"Closed {app_name}")
        return f"Cerré {app_name}."

    if action in ("kill", "force_close", "terminate"):
        if not matches and not _is_running_by_name(exe_stem):
            return f"'{app_name}' no está en ejecución."
        _close_app_by_name(exe_stem, force=True)
        _log(f"Force-closed {app_name}")
        return f"Cerré forzosamente {app_name}."

    if not matches:
        return f"No veo '{app_name}' en ejecución."

    hwnd, title = matches[0]

    # ── minimize (specific app) ───────────────────────────────────────────────
    if action in ("minimize", "minimizar"):
        for h, _ in matches:
            _sw_minimize(h)
        return f"{app_name} minimizada."

    # ── maximize (specific app) ───────────────────────────────────────────────
    if action in ("maximize", "maximizar"):
        for h, _ in matches:
            _sw_maximize(h)
        return f"{app_name} maximizada."

    # ── restore ───────────────────────────────────────────────────────────────
    if action in ("restore", "restaurar"):
        for h, _ in matches:
            _sw_restore(h)
        return f"{app_name} restaurada."

    # ── focus / switch to ─────────────────────────────────────────────────────
    if action in ("focus", "activate", "switch_to", "foco", "switch", "cambiar"):
        _bring_to_front(hwnd)
        return f"Enfoqué {app_name}."

    # ── fullscreen ────────────────────────────────────────────────────────────
    if action in ("fullscreen", "pantalla_completa", "full_screen",
                  "exit_fullscreen", "salir_pantalla_completa", "unfullscreen"):
        _bring_to_front(hwnd)
        time.sleep(0.2)
        import pyautogui
        pyautogui.press('f11')
        return f"Pantalla completa alternada para {app_name}."

    return f"Acción desconocida: '{action}'."
