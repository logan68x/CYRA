import os
import sys
import time
import subprocess
import urllib.parse
import webbrowser
try:
    import pyautogui
except ImportError:
    pyautogui = None

def _find_spotify_exe():
    candidates = [
        os.path.expandvars(r"%LOCALAPPDATA%\Spotify\Spotify.exe"),
        os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe"),
        r"C:\Program Files\Spotify\Spotify.exe",
        r"C:\Program Files (x86)\Spotify\Spotify.exe",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None

def _open_spotify_search(query: str, kind: str = "track") -> bool:
    encoded = urllib.parse.quote(query)
    try:
        os.startfile(f"spotify:search:{encoded}")
        return True
    except Exception:
        pass
    exe = _find_spotify_exe()
    if exe:
        try:
            subprocess.Popen([exe, f"spotify:search:{encoded}"])
            return True
        except Exception:
            pass
    try:
        url = f"https://open.spotify.com/search/{encoded}"
        webbrowser.open(url)
        return False
    except Exception:
        pass
    return False

def _control_with_web_api(action: str, query: str, kind: str, value: str, player=None):
    try:
        from actions import spotify_api
        if not spotify_api.status().get("connected"):
            return None
        # ... (API logic remains the same)
        if action in ("play", "playlist", "search") and query:
            results = spotify_api.search(query, 20)
            wanted = "playlist" if action == "playlist" or kind == "playlist" else kind
            filtered = [item for item in results if item.get("type") == wanted]
            candidates = filtered or results
            if not candidates:
                return f"No encontré '{query}' en Spotify."
            if action == "search":
                names = [item.get("name", "") for item in candidates[:5] if item.get("name")]
                return "Encontré en Spotify: " + ", ".join(names) + "."
            selected = candidates[0]
            spotify_api.control("play", selected.get("uri", ""))
            return f"Reproduciendo {selected.get('name') or query} en Spotify."

        if action in ("play", "resume"):
            spotify_api.control("play")
            return "Reanudando la reproducción en Spotify."
        if action in ("pause", "stop"):
            spotify_api.control("pause")
            return "Reproducción pausada."
        if action == "toggle":
            current = spotify_api.dashboard().get("current") or {}
            target = "pause" if current.get("is_playing") else "play"
            spotify_api.control(target)
            return "Reproducción pausada." if target == "pause" else "Reanudando la reproducción."
        if action in ("next", "skip", "siguiente"):
            spotify_api.control("next")
            return "Siguiente canción."
        if action in ("previous", "prev", "back", "anterior"):
            spotify_api.control("previous")
            return "Volviendo a la canción anterior."
        if action == "volume" and value.isdigit():
            spotify_api.control("volume", value=int(value))
            return f"Volumen de Spotify ajustado al {max(0, min(int(value), 100))} por ciento."
        if action == "like":
            current = spotify_api.dashboard().get("current") or {}
            if not current.get("uri"):
                return "No hay una canción activa para guardar."
            spotify_api.control("unlike" if current.get("liked") else "like", current["uri"])
            return "Canción eliminada de Me gusta." if current.get("liked") else "Canción guardada en Me gusta."
        if action == "current":
            current = spotify_api.dashboard().get("current") or {}
            if not current:
                return "No hay una canción activa en Spotify."
            return f"Está sonando {current.get('name', 'esta canción')} de {current.get('artist', 'artista desconocido')}."
        if action == "playlist" and not query:
            playlists = spotify_api.library("playlists", 10)
            names = [item.get("name", "") for item in playlists[:5] if item.get("name")]
            return "Tus playlists son: " + ", ".join(names) + "." if names else "No encontré playlists en tu cuenta."
    except Exception as exc:
        return f"Spotify respondió con un error: {exc}"
    return None


def spotify_control(parameters: dict, player=None) -> str:
    action = (parameters.get("action") or "").lower().strip()
    query  = (
        parameters.get("query")
        or parameters.get("artist")
        or parameters.get("track")
        or parameters.get("playlist")
        or ""
    ).strip()
    kind   = (parameters.get("type") or "track").strip().lower()
    value  = str(parameters.get("value") or "").strip().lower()

    if not action and query:
        action = "play"
    if not action:
        return "Se requiere el parámetro 'action'."

    api_msg = _control_with_web_api(action, query, kind, value, player)
    if api_msg is not None:
        if player:
            player.write_log(f"🎵 Spotify: {api_msg}")
        return api_msg

    msg = ""

    if action in ("play", "search", "playlist") and query:
        native = _open_spotify_search(query, kind)
        time.sleep(2.5)
        if action == "play":
            try:
                # Usar computer_control para simular teclas de forma nativa
                time.sleep(0.5) # Eliminada importación conflictiva
                player.computer_control({"action": "press", "key": "enter"})
                time.sleep(0.4)
            except Exception:
                pass
        if native:
            msg = f"Buscando '{query}' en Spotify app."
        else:
            msg = f"Buscando '{query}' en Spotify Web (app no encontrada)."
        if action == "play":
            msg = f"Reproduciendo '{query}' en Spotify."

    elif action in ("play", "resume"):
        try:
            pyautogui.press("playpause")
        except Exception:
            pass
        msg = "Reanudando reproducción."

    elif action == "pause":
        try:
            pyautogui.press("playpause")
        except Exception:
            pass
        msg = "Pausando reproducción."

    elif action == "toggle":
        try:
            pyautogui.press("playpause")
        except Exception:
            pass
        msg = "Alternando reproducción."

    elif action == "next":
        try:
            pyautogui.press("nexttrack")
        except Exception:
            pass
        msg = "Siguiente canción."

    elif action == "previous":
        try:
            pyautogui.press("prevtrack")
        except Exception:
            pass
        msg = "Canción anterior."
    
    elif action == "volume":
        if value == "up":
            for _ in range(5):
                pyautogui.press("volumeup")
            msg = "Subiendo volumen."
        elif value == "down":
            for _ in range(5):
                pyautogui.press("volumedown")
            msg = "Bajando volumen."
        elif value == "mute":
            pyautogui.press("volumemute")
            msg = "Silenciando volumen."
        elif value.isdigit():
            # Control de volumen numérico nativo no es estándar con pyautogui, se omite por simplificar el fix
            msg = "El control numérico de volumen nativo no está disponible. Use 'up', 'down' o 'mute'."
        else:
            msg = "Valor de volumen no reconocido."
    
    elif action == "open":
        _open_spotify_search("")
        msg = "Abriendo Spotify."

    else:
        msg = f"Acción '{action}' no reconocida o parámetros insuficientes."

    if player:
        player.write_log(f"🎵 Spotify: {msg}")
    return msg