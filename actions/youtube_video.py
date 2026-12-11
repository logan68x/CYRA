"""youtube_video.py — Clean YouTube video launching action."""
import webbrowser
import urllib.parse
import urllib.request
import json
import re


def _get_first_video_id(query):
    """Obtiene el ID del primer video de YouTube para un query dado."""
    try:
        # Buscar en YouTube y extraer el primer video ID del HTML
        encoded = urllib.parse.quote(query)
        url = f"https://www.youtube.com/results?search_query={encoded}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            html = resp.read().decode("utf-8", errors="replace")
        # Buscar el primer videoId en el HTML
        match = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', html)
        if match:
            return match.group(1)
    except Exception:
        pass
    return None


def youtube_video(parameters: dict, response=None, player=None) -> str:
    """Search for and play a YouTube video in the default browser."""
    action = parameters.get("action", "play")
    query = parameters.get("query", "").strip()

    if action == "play":
        if not query:
            return ("ERROR: falta el parámetro 'query'. Vuelve a llamar a youtube_video con "
                    "action='play' y 'query' indicando exactamente qué reproducir "
                    "(por ejemplo el nombre de la canción o video que pidió el usuario).")
        try:
            video_id = _get_first_video_id(query)
            if video_id:
                url = f"https://www.youtube.com/watch?v={video_id}"
            else:
                # Fallback: abrir búsqueda
                encoded = urllib.parse.quote(query)
                url = f"https://www.youtube.com/results?search_query={encoded}"
            webbrowser.open(url)
            msg = f"Reproduciendo '{query}' en YouTube."
            if player:
                player.write_log(f"YT: {msg}")
            return msg
        except Exception as e:
            return f"Error al reproducir: {e}"

    elif action == "trending":
        region = parameters.get("region", "CO")
        url = f"https://www.youtube.com/feed/trending?gl={region}"
        webbrowser.open(url)
        return "Mostrando tendencias de YouTube."

    else:
        if not query:
            return "Necesito saber que queres buscar."
        encoded = urllib.parse.quote(query)
        url = f"https://www.youtube.com/results?search_query={encoded}"
        webbrowser.open(url)
        return f"Buscando '{query}' en YouTube."
