"""geolocation.py — Ubicación dinámica del usuario.

La ubicación se usa para el reporte matutino, el clima, Google Maps y cualquier
contexto basado en ubicación.

Prioridad de fuentes (de más a menos exacta):
  1. Ubicación manual fija guardada por el usuario (user_location_manual)
     -> nunca se sobreescribe automáticamente.
  2. Coordenadas GPS PRECISAS detectadas por el botón de configuración
     (user_lat/user_lon), igual que las que usa Google Maps. Se reverse-geocodean
     con Nominatim para obtener el nombre legible (ciudad/barrio/dirección).
  3. Detección dinámica por IP (menos precisa; útil al viajar sin GPS).
  4. Última ubicación conocida en config (fallback si no hay internet).

Nota: el botón de configuración obtiene coordenadas GPS de alta precisión desde
el navegador y las guarda con save_location_coords. Este módulo reutiliza ESAS
mismas coordenadas para que CYRA reporte exactamente la misma ubicación.
"""

import json
import time
import urllib.request
from pathlib import Path

API_CONFIG_PATH = Path(__file__).parent.parent / "config" / "api_keys.json"

# Caché en memoria: evita consultar la IP en cada mensaje.
_CACHE_TTL_SECONDS = 15 * 60  # refresca la ubicación como máximo cada 15 min
_cache = {"ts": 0.0, "data": None}


def _read_cfg() -> dict:
    try:
        return json.loads(API_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_cfg(cfg: dict) -> None:
    try:
        API_CONFIG_PATH.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
    except Exception:
        pass


def _reverse_geocode(lat: str, lon: str) -> str | None:
    """Convierte coordenadas GPS en un texto legible usando Nominatim.

    Es el MISMO servicio y formato que usa el botón de configuración, para que la
    ubicación de CYRA coincida con la que ve el usuario allí.
    """
    if not lat or not lon:
        return None
    try:
        url = (
            f"https://nominatim.openstreetmap.org/reverse?lat={lat}&lon={lon}"
            f"&format=json&accept-language=es&addressdetails=1&zoom=18"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "CYRA/1.0"})
        resp = urllib.request.urlopen(req, timeout=6)
        data = json.loads(resp.read().decode())
        a = data.get("address") or {}
        road = a.get("road") or a.get("street") or a.get("pedestrian") or ""
        hn = a.get("house_number") or ""
        nb = a.get("neighbourhood") or a.get("suburb") or a.get("quarter") or ""
        city = a.get("city") or a.get("town") or a.get("village") or a.get("municipality") or ""
        parts = []
        if road:
            parts.append(f"{road} #{hn}" if hn else road)
        if nb:
            parts.append(nb)
        if city:
            parts.append(city)
        if a.get("state"):
            parts.append(a["state"])
        if a.get("country"):
            parts.append(a["country"])
        loc = ", ".join(parts)
        return loc or None
    except Exception:
        return None


def _detect_by_ip() -> dict | None:
    """Consulta la ubicación actual por IP. Devuelve dict o None si falla."""
    providers = (
        ("https://ipapi.co/json/", "city", "region", "country_name", "latitude", "longitude"),
        ("https://ipinfo.io/json", "city", "region", "country", "loc", None),
    )
    for url, city_k, region_k, country_k, lat_k, lon_k in providers:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "CYRA/1.0"})
            resp = urllib.request.urlopen(req, timeout=5)
            data = json.loads(resp.read().decode())

            city = (data.get(city_k) or "").strip()
            if not city:
                continue
            region = (data.get(region_k) or "").strip()
            country = (data.get(country_k) or "").strip()

            # Coordenadas: ipapi usa lat/lon separados, ipinfo usa "loc"="lat,lon"
            if lon_k:  # ipapi
                lat = str(data.get(lat_k) or "").strip()
                lon = str(data.get(lon_k) or "").strip()
            else:  # ipinfo
                loc = (data.get("loc") or "").strip()
                lat, _, lon = loc.partition(",")
                lat, lon = lat.strip(), lon.strip()

            location = ", ".join(filter(None, [city, region, country]))
            return {"city": city, "location": location, "lat": lat, "lon": lon}
        except Exception:
            continue
    return None


def get_current_location(force_refresh: bool = False) -> dict:
    """Devuelve la ubicación actual del usuario, recalculándola si es necesario.

    Returns dict con: location (texto legible), city, lat, lon, source.
    """
    cfg = _read_cfg()

    # 1) Ubicación fija manual -> tiene prioridad absoluta, no se recalcula.
    manual = (cfg.get("user_location_manual") or "").strip()
    if manual:
        return {
            "location": manual,
            "city": manual.split(",")[0].strip(),
            "lat": str(cfg.get("user_lat_manual") or cfg.get("user_lat") or "").strip(),
            "lon": str(cfg.get("user_lon_manual") or cfg.get("user_lon") or "").strip(),
            "source": "manual",
        }

    # 2) Caché en memoria (evita llamadas repetidas por cada mensaje).
    now = time.time()
    if not force_refresh and _cache["data"] and (now - _cache["ts"]) < _CACHE_TTL_SECONDS:
        return _cache["data"]

    # 3) Coordenadas GPS PRECISAS del botón de configuración (máxima exactitud).
    if cfg.get("user_coords_precise"):
        lat = str(cfg.get("user_lat") or "").strip()
        lon = str(cfg.get("user_lon") or "").strip()
        if lat and lon:
            # Usar el nombre ya guardado si existe; si no, reverse-geocodear.
            loc = (cfg.get("user_location") or "").strip()
            if not loc or "(aprox. por IP)" in loc:
                loc = _reverse_geocode(lat, lon) or loc
                if loc:
                    cfg["user_location"] = loc
                    _write_cfg(cfg)
            result = {
                "location": loc,
                "city": loc.split(",")[0].strip() if loc else "",
                "lat": lat,
                "lon": lon,
                "source": "gps",
            }
            _cache["ts"] = now
            _cache["data"] = result
            return result

    # 4) Ubicación configurada por el usuario (lo que muestra Configuración).
    #    Es la FUENTE DE VERDAD: NO se sobrescribe por IP. Así CYRA siempre
    #    coincide con lo que el usuario ve/definió en Configuración.
    loc_cfg = (cfg.get("user_location") or "").strip()
    if loc_cfg and "(aprox. por IP)" not in loc_cfg:
        result = {
            "location": loc_cfg,
            "city": loc_cfg.split(",")[0].strip(),
            "lat": str(cfg.get("user_lat") or "").strip(),
            "lon": str(cfg.get("user_lon") or "").strip(),
            "source": "config",
        }
        _cache["ts"] = now
        _cache["data"] = result
        return result

    # 5) Detección dinámica por IP (solo si NO hay nada configurado).
    detected = _detect_by_ip()
    if detected:
        result = {
            "location": detected["location"],
            "city": detected["city"],
            "lat": detected["lat"],
            "lon": detected["lon"],
            "source": "ip",
        }
        # Persistir en config para fallback offline y para Maps/clima.
        prev_city = (cfg.get("user_location") or "").split(",")[0].strip().lower()
        cfg["user_location"] = detected["location"]
        if detected["lat"] and detected["lon"]:
            cfg["user_lat"] = detected["lat"]
            cfg["user_lon"] = detected["lon"]
            # Las coords por IP NO son precisas: quitar el flag de GPS preciso.
            cfg["user_coords_precise"] = False
        cfg["user_location_updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        # Marca si el usuario cambió de ciudad (viajó) desde la última detección.
        result["changed"] = bool(prev_city and prev_city != detected["city"].strip().lower())
        _write_cfg(cfg)

        _cache["ts"] = now
        _cache["data"] = result
        return result

    # 6) Fallback: última ubicación conocida guardada en config.
    loc = (cfg.get("user_location") or "").strip()
    fallback = {
        "location": loc,
        "city": loc.split(",")[0].strip() if loc else "",
        "lat": str(cfg.get("user_lat") or "").strip(),
        "lon": str(cfg.get("user_lon") or "").strip(),
        "source": "cache",
    }
    if loc:
        _cache["ts"] = now
        _cache["data"] = fallback
    return fallback


def get_location_text(force_refresh: bool = False) -> str:
    """Atajo: devuelve solo el texto legible de la ubicación actual."""
    return get_current_location(force_refresh=force_refresh).get("location", "")


def invalidate_cache() -> None:
    """Limpia la caché en memoria (p.ej. tras guardar nuevas coordenadas GPS)."""
    _cache["ts"] = 0.0
    _cache["data"] = None
