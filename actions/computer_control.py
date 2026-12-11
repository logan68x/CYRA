"""computer_control.py — Direct computer control via pyautogui."""
import time

try:
    import pyautogui
    pyautogui.FAILSAFE = False
    pyautogui.PAUSE = 0.05
except ImportError:
    pyautogui = None


def computer_control(parameters: dict, response=None, player=None) -> str:
    """Direct computer control: type, click, hotkeys, scroll, move, screenshot, etc."""
    if pyautogui is None:
        return "pyautogui not available."

    action = (parameters.get("action") or "").lower().strip()

    # ---- type ----
    if action in ("type", "smart_type"):
        text = parameters.get("text", "")
        if not text:
            return "No text provided."
        clear_first = parameters.get("clear_first", True)
        if clear_first:
            pyautogui.hotkey("ctrl", "a")
            time.sleep(0.05)
        pyautogui.write(text, interval=0.03)
        return f"Typed: {text[:60]}"

    # ---- press single key ----
    elif action == "press":
        key = parameters.get("key", "")
        if not key:
            return "No key provided."
        pyautogui.press(key)
        return f"Pressed '{key}'."

    # ---- hotkey / key combo ----
    elif action == "hotkey":
        keys = parameters.get("keys", "")
        if not keys:
            return "No keys provided."
        parts = [k.strip() for k in keys.replace("+", " ").split()]
        pyautogui.hotkey(*parts)
        return f"Hotkey '{keys}' sent."

    # ---- click ----
    elif action in ("click", "left_click"):
        x = parameters.get("x")
        y = parameters.get("y")
        if x is not None and y is not None:
            pyautogui.click(int(x), int(y))
            return f"Clicked at ({x}, {y})."
        pyautogui.click()
        return "Clicked at current position."

    elif action == "double_click":
        x = parameters.get("x")
        y = parameters.get("y")
        if x is not None and y is not None:
            pyautogui.doubleClick(int(x), int(y))
        else:
            pyautogui.doubleClick()
        return "Double-clicked."

    elif action == "right_click":
        x = parameters.get("x")
        y = parameters.get("y")
        if x is not None and y is not None:
            pyautogui.rightClick(int(x), int(y))
        else:
            pyautogui.rightClick()
        return "Right-clicked."

    # ---- scroll ----
    elif action == "scroll":
        direction = (parameters.get("direction") or "down").lower()
        amount = int(parameters.get("amount") or 3)
        clicks = amount if direction == "up" else -amount
        pyautogui.scroll(clicks)
        return f"Scrolled {direction} {amount}."

    # ---- move mouse ----
    elif action == "move":
        x = parameters.get("x")
        y = parameters.get("y")
        if x is None or y is None:
            return "x and y required for move."
        pyautogui.moveTo(int(x), int(y), duration=0.2)
        return f"Mouse moved to ({x}, {y})."

    # ---- copy / paste ----
    elif action == "copy":
        pyautogui.hotkey("ctrl", "c")
        return "Copied."

    elif action == "paste":
        text = parameters.get("text")
        if text:
            import pyperclip
            pyperclip.copy(text)
        pyautogui.hotkey("ctrl", "v")
        return "Pasted."

    # ---- screenshot ----
    elif action == "screenshot":
        path = parameters.get("path") or "screenshot.png"
        img = pyautogui.screenshot()
        img.save(path)
        return f"Screenshot saved to {path}."

    # ---- wait ----
    elif action == "wait":
        seconds = float(parameters.get("seconds") or 1)
        time.sleep(seconds)
        return f"Waited {seconds}s."

    # ---- clear field ----
    elif action == "clear_field":
        pyautogui.hotkey("ctrl", "a")
        time.sleep(0.05)
        pyautogui.press("delete")
        return "Field cleared."

    # ---- focus window ----
    elif action == "focus_window":
        title = parameters.get("title", "")
        if not title:
            return "No window title provided."
        try:
            import pygetwindow as gw
            wins = gw.getWindowsWithTitle(title)
            if not wins:
                return f"Window '{title}' not found."
            w = wins[0]
            if w.isMinimized:
                w.restore()
            w.activate()
            return f"Focused '{w.title}'."
        except Exception as e:
            return f"Failed to focus window: {e}"

    # ---- screen_find / screen_click (basic fallback without vision) ----
    elif action in ("screen_find", "screen_click"):
        return "screen_find requires vision module. Use visual_click instead."

    # ---- random_data / user_data ----
    elif action == "random_data":
        import random, string
        dtype = (parameters.get("type") or "text").lower()
        if dtype == "email":
            name = "".join(random.choices(string.ascii_lowercase, k=7))
            return f"{name}@example.com"
        elif dtype == "phone":
            return f"+1{''.join(random.choices(string.digits, k=10))}"
        elif dtype == "number":
            return str(random.randint(1000, 9999))
        else:
            return "".join(random.choices(string.ascii_letters, k=10))

    elif action == "user_data":
        field = (parameters.get("field") or "").lower()
        try:
            import json
            from pathlib import Path
            profile = json.loads((Path(__file__).parent.parent / "config" / "user_profile.json").read_text(encoding="utf-8"))
            return str(profile.get(field, f"Field '{field}' not found."))
        except Exception as e:
            return f"Could not read user profile: {e}"

    return f"Unknown action '{action}'."


# Keep backward compat — computer_settings still callable from old code
def computer_settings(parameters: dict, response=None, player=None) -> str:
    """Legacy wrapper — routes volume/window actions."""
    action = (parameters.get("action") or "").lower()

    if action == "volume":
        value = parameters.get("value", "")
        try:
            if str(value).isdigit():
                target = int(value)
                try:
                    from ctypes import cast, POINTER
                    from comtypes import CoInitialize, CoUninitialize
                    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
                    CoInitialize()
                    devices = AudioUtilities.GetSpeakers()
                    interface = devices.Activate(IAudioEndpointVolume._iid_, 1, None)
                    volume_ctrl = cast(interface, POINTER(IAudioEndpointVolume))
                    volume_ctrl.SetMasterVolumeLevelScalar(max(0.0, min(1.0, target / 100.0)), None)
                    CoUninitialize()
                    return f"Volume set to {target}%."
                except Exception as e:
                    return f"Could not set volume: {e}"
            else:
                import pyautogui as _pg
                v = value.lower()
                if "up" in v or "subir" in v:
                    _pg.press("volumeup", presses=5); return "Volume increased."
                elif "down" in v or "bajar" in v:
                    _pg.press("volumedown", presses=5); return "Volume decreased."
                elif "mute" in v or "silenciar" in v:
                    _pg.press("volumemute"); return "Muted."
                return f"Unknown volume value: {value}"
        except Exception as e:
            return f"Volume error: {e}"

    return f"Settings action '{action}' not supported."
