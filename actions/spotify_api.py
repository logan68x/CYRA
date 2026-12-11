"""Integración Spotify Web API para el reproductor nativo de CYRA (OAuth PKCE)."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
SETTINGS_PATH = CONFIG_DIR / "api_keys.json"
TOKEN_PATH = CONFIG_DIR / "spotify_token.json"
AUTH_PATH = CONFIG_DIR / "spotify_auth_pending.json"
DEFAULT_REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = " ".join([
    "user-read-private", "user-read-playback-state", "user-read-currently-playing",
    "user-modify-playback-state", "user-library-read", "user-library-modify",
    "playlist-read-private", "playlist-read-collaborative",
])
API = "https://api.spotify.com/v1"
_server_lock = threading.Lock()
_server_running = False


def _read(path: Path, fallback=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return fallback if fallback is not None else {}


def _write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _settings() -> dict:
    return _read(SETTINGS_PATH, {})


def save_spotify_settings(client_id: str, redirect_uri: str = DEFAULT_REDIRECT) -> dict:
    client_id = str(client_id or "").strip()
    redirect_uri = str(redirect_uri or DEFAULT_REDIRECT).strip()
    parsed = urllib.parse.urlparse(redirect_uri)
    if not client_id:
        raise ValueError("Ingresá el Client ID de la aplicación Spotify.")
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port:
        raise ValueError("La redirección debe usar http://127.0.0.1:PUERTO/callback.")
    data = _settings()
    data["spotify_client_id"] = client_id
    data["spotify_redirect_uri"] = redirect_uri
    _write(SETTINGS_PATH, data)
    return {"client_id": client_id, "redirect_uri": redirect_uri}


def _token_request(data: dict) -> dict:
    request = urllib.request.Request(
        "https://accounts.spotify.com/api/token",
        data=urllib.parse.urlencode(data).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        token = json.loads(response.read().decode("utf-8"))
    token["expires_at"] = int(time.time()) + int(token.get("expires_in", 3600)) - 60
    return token


def _access_token() -> str:
    token = _read(TOKEN_PATH, {})
    if not token.get("access_token"):
        raise PermissionError("Spotify no está conectado.")
    if int(token.get("expires_at", 0)) <= int(time.time()):
        settings = _settings()
        refresh = token.get("refresh_token")
        if not refresh:
            raise PermissionError("La sesión de Spotify venció. Vuelva a conectarla.")
        renewed = _token_request({
            "client_id": settings.get("spotify_client_id", ""),
            "grant_type": "refresh_token",
            "refresh_token": refresh,
        })
        renewed["refresh_token"] = renewed.get("refresh_token") or refresh
        _write(TOKEN_PATH, renewed)
        token = renewed
    return str(token["access_token"])


def _api(method: str, path: str, params=None, body=None):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    payload = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=payload, method=method.upper(), headers={
        "Authorization": "Bearer " + _access_token(),
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(request, timeout=18) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("error", {})
            message = detail.get("message") if isinstance(detail, dict) else str(detail)
        except Exception:
            message = str(exc)
        if exc.code == 403:
            message = "Spotify rechazó esta acción. El control de reproducción normalmente requiere Premium y un dispositivo activo."
        elif exc.code == 404:
            message = "No hay un dispositivo Spotify activo. Abra Spotify en algún dispositivo y vuelva a intentarlo."
        raise RuntimeError(message or f"Spotify respondió HTTP {exc.code}") from exc


def start_authorization(client_id: str = "", redirect_uri: str = DEFAULT_REDIRECT) -> dict:
    global _server_running
    settings = _settings()
    client_id = str(client_id or settings.get("spotify_client_id", "")).strip()
    redirect_uri = str(redirect_uri or settings.get("spotify_redirect_uri") or DEFAULT_REDIRECT).strip()
    save_spotify_settings(client_id, redirect_uri)
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    _write(AUTH_PATH, {"state": state, "verifier": verifier, "status": "waiting", "created_at": int(time.time())})
    auth_url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": client_id, "response_type": "code", "redirect_uri": redirect_uri,
        "scope": SCOPES, "state": state, "code_challenge_method": "S256", "code_challenge": challenge,
    })

    parsed = urllib.parse.urlparse(redirect_uri)
    with _server_lock:
        if not _server_running:
            _server_running = True
            threading.Thread(target=_serve_callback, args=(parsed.port, parsed.path or "/callback"), daemon=True).start()
    webbrowser.open(auth_url)
    return {"ok": True, "status": "waiting", "authorization_url": auth_url}


def _serve_callback(port: int, callback_path: str) -> None:
    global _server_running

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            return

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != callback_path:
                self.send_error(404)
                return
            query = urllib.parse.parse_qs(parsed.query)
            pending = _read(AUTH_PATH, {})
            ok = False
            message = "No fue posible autorizar Spotify."
            try:
                if query.get("state", [""])[0] != pending.get("state"):
                    raise ValueError("La validación de seguridad no coincide.")
                if query.get("error"):
                    raise ValueError("La autorización fue cancelada.")
                code = query.get("code", [""])[0]
                settings = _settings()
                token = _token_request({
                    "client_id": settings.get("spotify_client_id", ""), "grant_type": "authorization_code",
                    "code": code, "redirect_uri": settings.get("spotify_redirect_uri", DEFAULT_REDIRECT),
                    "code_verifier": pending.get("verifier", ""),
                })
                _write(TOKEN_PATH, token)
                pending.update({"status": "connected", "error": ""})
                ok, message = True, "Spotify quedó conectado con CYRA. Puede cerrar esta pestaña."
            except Exception as exc:
                pending.update({"status": "error", "error": str(exc)})
                message = str(exc)
            _write(AUTH_PATH, pending)
            body = ("<html><body style='background:#05100b;color:#dfffea;font-family:Segoe UI;padding:60px;text-align:center'>"
                    f"<h1>{'Spotify conectado' if ok else 'No se pudo conectar'}</h1><p>{message}</p></body></html>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            threading.Thread(target=self.server.shutdown, daemon=True).start()

    shutdown_timer = None
    try:
        server = HTTPServer(("127.0.0.1", int(port)), Handler)
        shutdown_timer = threading.Timer(180, server.shutdown)
        shutdown_timer.daemon = True
        shutdown_timer.start()
        server.serve_forever(poll_interval=.25)
        server.server_close()
    except Exception as exc:
        pending = _read(AUTH_PATH, {})
        pending.update({"status": "error", "error": f"No se pudo abrir el puerto local {port}: {exc}"})
        _write(AUTH_PATH, pending)
    finally:
        if shutdown_timer:
            shutdown_timer.cancel()
        with _server_lock:
            _server_running = False


def _image(item: dict) -> str:
    images = item.get("images") or (item.get("album") or {}).get("images") or []
    return images[0].get("url", "") if images else ""


def _track(item: dict) -> dict:
    artists = ", ".join(x.get("name", "") for x in item.get("artists", []))
    return {"id": item.get("id", ""), "uri": item.get("uri", ""), "name": item.get("name", ""),
            "artist": artists, "image": _image(item), "duration_ms": item.get("duration_ms", 0), "type": "track"}


def status() -> dict:
    settings = _settings()
    pending = _read(AUTH_PATH, {})
    base = {"configured": bool(settings.get("spotify_client_id")), "connected": TOKEN_PATH.exists(),
            "client_id": settings.get("spotify_client_id", ""),
            "redirect_uri": settings.get("spotify_redirect_uri", DEFAULT_REDIRECT),
            "auth_status": pending.get("status", "idle"), "auth_error": pending.get("error", "")}
    if base["connected"]:
        try:
            profile = _api("GET", "/me")
            base["profile"] = {"name": profile.get("display_name") or "Spotify", "image": _image(profile), "product": profile.get("product", "")}
        except Exception as exc:
            base.update({"connected": False, "auth_error": str(exc)})
    return base


def dashboard() -> dict:
    playback = _api("GET", "/me/player")
    current = _track(playback.get("item") or {}) if playback and playback.get("item") else None
    if current:
        current.update({"is_playing": bool(playback.get("is_playing")), "progress_ms": playback.get("progress_ms", 0),
                        "volume": (playback.get("device") or {}).get("volume_percent", 0),
                        "device": (playback.get("device") or {}).get("name", "")})
        try:
            current["liked"] = bool(_api("GET", "/me/library/contains", {"uris": current["uri"]})[0])
        except Exception:
            current["liked"] = False
    return {"current": current}


def library(kind: str = "liked", limit: int = 20) -> list[dict]:
    limit = max(1, min(int(limit), 50))
    if kind == "playlists":
        data = _api("GET", "/me/playlists", {"limit": limit})
        return [{"id": x.get("id", ""), "uri": x.get("uri", ""), "name": x.get("name", ""),
                 "owner": (x.get("owner") or {}).get("display_name", ""), "image": _image(x), "type": "playlist"}
                for x in data.get("items", [])]
    data = _api("GET", "/me/tracks", {"limit": limit})
    return [_track(x.get("track") or {}) | {"liked": True} for x in data.get("items", []) if x.get("track")]


def search(query: str, limit: int = 20) -> list[dict]:
    query = str(query or "").strip()
    if not query:
        return []
    data = _api("GET", "/search", {"q": query, "type": "track,playlist", "limit": max(1, min(int(limit), 25))})
    tracks = [_track(x) for x in (data.get("tracks") or {}).get("items", [])]
    playlists = [{"id": x.get("id", ""), "uri": x.get("uri", ""), "name": x.get("name", ""),
                  "owner": (x.get("owner") or {}).get("display_name", ""), "image": _image(x), "type": "playlist"}
                 for x in (data.get("playlists") or {}).get("items", []) if x]
    return tracks + playlists


def control(action: str, uri: str = "", value=None) -> dict:
    action = str(action or "").lower()
    if action == "play":
        body = {"context_uri": uri} if uri.startswith(("spotify:playlist:", "spotify:album:")) else {"uris": [uri]} if uri else None
        _api("PUT", "/me/player/play", body=body)
    elif action == "pause":
        _api("PUT", "/me/player/pause")
    elif action == "next":
        _api("POST", "/me/player/next")
    elif action == "previous":
        _api("POST", "/me/player/previous")
    elif action == "volume":
        _api("PUT", "/me/player/volume", {"volume_percent": max(0, min(int(value), 100))})
    elif action == "like":
        if not uri:
            raise ValueError("No hay una canción seleccionada.")
        _api("PUT", "/me/library", {"uris": uri})
    elif action == "unlike":
        _api("DELETE", "/me/library", {"uris": uri})
    else:
        raise ValueError("Acción de Spotify no reconocida.")
    return {"ok": True}


def disconnect() -> None:
    if TOKEN_PATH.exists():
        TOKEN_PATH.unlink()
    if AUTH_PATH.exists():
        AUTH_PATH.unlink()
