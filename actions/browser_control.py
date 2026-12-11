import time
import urllib.parse
import webbrowser
import pyautogui
import pygetwindow as gw

# YouTube keyboard shortcuts
_YT_PLAY_PAUSE  = 'k'
_YT_FULLSCREEN  = 'f'
_YT_MUTE        = 'm'
_YT_NEXT_FRAME  = '.'
_YT_SEEK_FWD    = 'l'
_YT_SEEK_BACK   = 'j'

_BROWSER_KEYWORDS = ["Chrome", "Edge", "Firefox", "Brave", "Opera"]


def _find_browser_window(prefer_youtube=False):
    """Return the best matching browser window. Prefers YouTube tabs if requested."""
    all_wins = [w for w in gw.getAllWindows() if w.title.strip()]
    youtube_wins = []
    other_wins = []
    for w in all_wins:
        title_l = w.title.lower()
        is_browser = any(kw.lower() in title_l for kw in _BROWSER_KEYWORDS)
        if not is_browser:
            continue
        if "youtube" in title_l:
            youtube_wins.append(w)
        else:
            other_wins.append(w)
    if prefer_youtube and youtube_wins:
        return youtube_wins[0]
    if youtube_wins:
        return youtube_wins[0]
    if other_wins:
        return other_wins[0]
    return None


def _get_media_info():
    """
    Detect what's currently playing by reading browser window titles.
    Returns a dict with 'title', 'source', 'window_title'.
    """
    all_wins = [w for w in gw.getAllWindows() if w.title.strip()]
    for w in all_wins:
        title_l = w.title.lower()
        is_browser = any(kw.lower() in title_l for kw in _BROWSER_KEYWORDS)
        if not is_browser:
            continue
        # YouTube: title format is "Video Title - YouTube"
        if "youtube" in title_l and " - youtube" in title_l:
            video_title = w.title.split(" - YouTube")[0].strip()
            # Strip browser name suffix if present (e.g. "- Brave")
            for kw in _BROWSER_KEYWORDS:
                if video_title.lower().endswith(f"- {kw.lower()}"):
                    video_title = video_title[:-(len(kw) + 2)].strip()
            return {"title": video_title, "source": "YouTube", "window": w}
        # Generic media page
        if any(s in title_l for s in ["twitch", "netflix", "disney", "hbo", "prime video", "spotify"]):
            return {"title": w.title, "source": "browser", "window": w}
    return None


def _focus_window(win):
    """Focus a window reliably."""
    try:
        if win.isMinimized:
            win.restore()
        win.activate()
        time.sleep(0.2)
    except Exception:
        pass


def browser_control(parameters: dict, player=None) -> str:
    """
    Controla el navegador activo del usuario (Chrome, Edge, Firefox, etc.) mediante simulación de teclado.
    """
    action = parameters.get("action", "").lower().strip()

    # Abrir y buscar también debe funcionar cuando todavía no existe una
    # ventana detectable. webbrowser usa el navegador predeterminado de Windows.
    if action in {"open", "open_browser", "go_to", "search", "new_tab"}:
        target_window = _find_browser_window()
        url = str(parameters.get("url") or "").strip()
        query = str(parameters.get("query") or "").strip()
        if action == "search" and query:
            url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(query)
        if action in {"open", "open_browser"} and not url:
            url = "https://www.google.com/"
        if not target_window and url:
            opened = webbrowser.open(url, new=2, autoraise=True)
            return f"Navegador abierto en {url}." if opened else "Windows no pudo abrir el navegador predeterminado."

    # ── Media controls ──────────────────────────────────────────────────────
    if action == "media_info":
        info = _get_media_info()
        if info:
            return f"Reproduciendo: '{info['title']}' en {info['source']}."
        return "No detecté ningún video reproduciéndose en el navegador."

    if action == "media_play_pause":
        info = _get_media_info()
        win = info["window"] if info else _find_browser_window(prefer_youtube=True)
        if not win:
            return "No encontré ningún navegador con video activo."
        _focus_window(win)
        # YouTube: 'k' is play/pause. Fallback: spacebar
        if info and info["source"] == "YouTube":
            pyautogui.press(_YT_PLAY_PAUSE)
        else:
            pyautogui.press('space')
        title = info["title"] if info else win.title
        return f"Play/Pause enviado — '{title}'."

    if action == "media_next":
        info = _get_media_info()
        win = info["window"] if info else _find_browser_window(prefer_youtube=True)
        if not win:
            return "No encontré ningún navegador con video activo."
        _focus_window(win)
        # YouTube: Shift+N = next video
        pyautogui.hotkey('shift', 'n')
        return "Siguiente video."

    if action == "media_prev":
        info = _get_media_info()
        win = info["window"] if info else _find_browser_window(prefer_youtube=True)
        if not win:
            return "No encontré ningún navegador con video activo."
        _focus_window(win)
        # YouTube: Shift+P = previous video
        pyautogui.hotkey('shift', 'p')
        return "Video anterior."

    if action == "media_fullscreen":
        info = _get_media_info()
        win = info["window"] if info else _find_browser_window(prefer_youtube=True)
        if not win:
            return "No encontré ningún navegador con video activo."
        _focus_window(win)
        pyautogui.press(_YT_FULLSCREEN)
        return "Pantalla completa activada."

    if action == "media_mute":
        info = _get_media_info()
        win = info["window"] if info else _find_browser_window(prefer_youtube=True)
        if not win:
            return "No encontré ningún navegador con video activo."
        _focus_window(win)
        pyautogui.press(_YT_MUTE)
        return "Audio del video silenciado."

    # ── Navigation controls ──────────────────────────────────────────────────
    target_window = _find_browser_window()
    if not target_window:
        return "No se encontró ningún navegador (Chrome, Edge, Firefox, etc.) abierto en la pantalla."

    try:
        _focus_window(target_window)

        if action == "go_to":
            url = parameters.get("url", "")
            if not url:
                return "Error: Falta la URL."
            # Usar pyautogui.write para la barra de direcciones
            pyautogui.hotkey('ctrl', 'l')
            time.sleep(0.1)
            pyautogui.write(url, interval=0.005)
            pyautogui.press('enter')
            return f"Navegando a {url}."

        elif action == "search":
            query = parameters.get("query", "")
            if not query:
                return "Error: Falta la búsqueda (query)."
            # Usar pyautogui.write para la barra de direcciones
            pyautogui.hotkey('ctrl', 'l')
            time.sleep(0.1)
            pyautogui.write(query, interval=0.005)
            pyautogui.press('enter')
            return f"Buscando '{query}' en la ventana '{target_window.title}'."

        elif action == "new_tab":
            url = parameters.get("url", "")
            pyautogui.hotkey('ctrl', 't')
            time.sleep(0.3)
            if url:
                pyautogui.write(url, interval=0.01)
                pyautogui.press('enter')
                return f"Nueva pestaña abierta y navegando a {url}."
            return "Nueva pestaña abierta."

        elif action == "close_tab":
            pyautogui.hotkey('ctrl', 'w')
            return "Pestaña actual cerrada."

        elif action == "scroll":
            direction = parameters.get("direction", "down")
            # Aumentar el tiempo de espera para asegurar el foco
            time.sleep(0.2) 
            pyautogui.scroll(-3 if direction == "down" else 3) # Usar scroll nativo
            return f"Scroll hacia {direction}."

        else:
            return f"Acción '{action}' no reconocida."

    except Exception as e:
        return f"Error al controlar el navegador: {str(e)}"
