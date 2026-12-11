"""Biblioteca local y descubrimiento geográfico de radios/streams para CYRA."""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List


BASE_DIR = Path(__file__).resolve().parent.parent
LIBRARY_FILE = BASE_DIR / "config" / "media_sources.json"
CACHE_SECONDS = 30 * 60
_nearby_cache: Dict[str, Any] = {"ts": 0.0, "items": [], "place": {}}

COUNTRY_CODES = {
    "argentina": "AR", "uruguay": "UY", "chile": "CL", "paraguay": "PY",
    "bolivia": "BO", "peru": "PE", "perú": "PE", "brasil": "BR",
    "brazil": "BR", "colombia": "CO", "ecuador": "EC", "venezuela": "VE",
    "mexico": "MX", "méxico": "MX", "españa": "ES", "spain": "ES",
    "estados unidos": "US", "united states": "US",
}


def _load() -> dict:
    if not LIBRARY_FILE.exists():
        return {"sources": []}
    try:
        data = json.loads(LIBRARY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"sources": []}
    except Exception:
        return {"sources": []}


def _save(data: dict) -> None:
    LIBRARY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = LIBRARY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(LIBRARY_FILE)


def _place() -> dict:
    try:
        from actions.geolocation import get_current_location
        location = get_current_location().get("location", "")
    except Exception:
        location = ""
    parts = [p.strip() for p in str(location).split(",") if p.strip()]
    country = parts[-1] if parts else ""
    region = parts[-2] if len(parts) >= 2 else ""
    city = parts[-3] if len(parts) >= 3 else (parts[0] if parts else "")
    # Una ubicación corta suele ser Ciudad, Provincia, País; una larga puede incluir calle/barrio.
    if len(parts) == 2:
        city, country, region = parts[0], parts[1], ""
    return {
        "location": location,
        "city": city,
        "region": region,
        "country": country,
        "country_code": COUNTRY_CODES.get(country.casefold(), ""),
    }


def _normalize_source(source: dict, *, nearby: bool = False) -> dict:
    url = str(source.get("url_resolved") or source.get("url") or "").strip()
    return {
        "id": str(source.get("id") or source.get("stationuuid") or uuid.uuid4().hex),
        "name": str(source.get("name") or "Emisión sin nombre").strip()[:120],
        "url": url,
        "kind": str(source.get("kind") or "radio").lower(),
        "city": str(source.get("city") or "").strip(),
        "region": str(source.get("region") or source.get("state") or "").strip(),
        "country": str(source.get("country") or "").strip(),
        "favicon": str(source.get("favicon") or "").strip(),
        "homepage": str(source.get("homepage") or "").strip(),
        "tags": str(source.get("tags") or "").strip(),
        "bitrate": int(source.get("bitrate") or 0),
        "nearby": bool(nearby),
        "proximity": str(source.get("proximity") or ""),
    }


def list_sources() -> dict:
    place = _place()
    sources = [_normalize_source(x) for x in _load().get("sources", []) if isinstance(x, dict)]
    return {"ok": True, "sources": sources, "place": place}


def add_source(name: str, url: str, kind: str = "youtube", city: str = "", country: str = "") -> dict:
    clean_url = str(url or "").strip()
    parsed = urllib.parse.urlparse(clean_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {"ok": False, "error": "Ingrese una URL http(s) válida."}
    clean_kind = str(kind or "stream").lower()
    if clean_kind not in {"youtube", "radio", "stream"}:
        clean_kind = "stream"
    host = (parsed.hostname or "").casefold()
    if "youtube.com" in host or "youtu.be" in host:
        clean_kind = "youtube"
    item = _normalize_source({
        "id": uuid.uuid4().hex,
        "name": str(name or parsed.netloc).strip(),
        "url": clean_url,
        "kind": clean_kind,
        "city": city,
        "country": country,
    })
    data = _load()
    sources = data.setdefault("sources", [])
    duplicate = next((x for x in sources if str(x.get("url", "")).rstrip("/") == clean_url.rstrip("/")), None)
    if duplicate:
        return {"ok": True, "source": _normalize_source(duplicate), "duplicate": True}
    sources.append(item)
    _save(data)
    return {"ok": True, "source": item}


def add_discovered_source(source: dict) -> dict:
    if not isinstance(source, dict):
        return {"ok": False, "error": "Fuente inválida."}
    result = add_source(source.get("name", ""), source.get("url", ""), source.get("kind", "radio"), source.get("city", ""), source.get("country", ""))
    if result.get("ok"):
        data = _load()
        for item in data.get("sources", []):
            if item.get("url") == result["source"]["url"]:
                item.update({k: source.get(k, item.get(k, "")) for k in ("region", "favicon", "homepage", "tags", "bitrate")})
        _save(data)
    return result


def delete_source(source_id: str) -> dict:
    data = _load()
    old = data.get("sources", [])
    data["sources"] = [x for x in old if str(x.get("id")) != str(source_id)]
    _save(data)
    return {"ok": True, "deleted": len(old) - len(data["sources"])}


def discover_nearby_radios(force: bool = False) -> dict:
    place = _place()
    now = time.time()
    if not force and _nearby_cache["items"] and now - _nearby_cache["ts"] < CACHE_SECONDS and _nearby_cache["place"] == place:
        return {"ok": True, "sources": _nearby_cache["items"], "place": place, "cached": True}

    params = {"hidebroken": "true", "order": "clickcount", "reverse": "true", "limit": "50"}
    if place["country_code"]:
        params["countrycode"] = place["country_code"]
    elif place["country"]:
        params["country"] = place["country"]
    if place["region"]:
        params["state"] = place["region"]
    url = "https://de1.api.radio-browser.info/json/stations/search?" + urllib.parse.urlencode(params)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CYRA/1.0 (local media discovery)"})
        with urllib.request.urlopen(req, timeout=10) as response:
            rows = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return {"ok": False, "error": f"No se pudieron consultar radios cercanas: {exc}", "sources": [], "place": place}

    city_key = re.sub(r"\W+", " ", place["city"].casefold()).strip()
    items: List[dict] = []
    for row in rows if isinstance(rows, list) else []:
        if not row.get("url_resolved") and not row.get("url"):
            continue
        haystack = " ".join(str(row.get(k, "")) for k in ("name", "state", "tags", "homepage")).casefold()
        proximity = "same_city" if city_key and city_key in re.sub(r"\W+", " ", haystack) else ("same_region" if place["region"] else "same_country")
        row["city"] = place["city"] if proximity == "same_city" else ""
        row["proximity"] = proximity
        items.append(_normalize_source(row, nearby=True))
    items.sort(key=lambda x: ({"same_city": 0, "same_region": 1, "same_country": 2}.get(x["proximity"], 3), -x["bitrate"]))
    items = items[:30]
    _nearby_cache.update({"ts": now, "items": items, "place": place})
    return {"ok": True, "sources": items, "place": place}


def search_media_sources(query: str, kind: str = "all", limit: int = 30) -> dict:
    """Busca señales guardadas y radios públicas sin requerir una clave de API."""
    clean_query = " ".join(str(query or "").split())[:120]
    clean_kind = str(kind or "all").lower()
    if len(clean_query) < 2:
        return {"ok": False, "error": "Escriba al menos dos caracteres para buscar.", "sources": []}
    if clean_kind not in {"all", "radio", "youtube", "stream"}:
        clean_kind = "all"
    limit = max(5, min(int(limit or 30), 50))
    query_key = clean_query.casefold()

    saved = []
    for row in _load().get("sources", []):
        if not isinstance(row, dict):
            continue
        item = _normalize_source(row)
        haystack = " ".join(str(item.get(key, "")) for key in ("name", "city", "region", "country", "tags")).casefold()
        if query_key in haystack and (clean_kind == "all" or item["kind"] == clean_kind):
            item["saved"] = True
            saved.append(item)

    online: List[dict] = []
    if clean_kind in {"all", "radio"}:
        params = {
            "name": clean_query,
            "nameExact": "false",
            "hidebroken": "true",
            "order": "clickcount",
            "reverse": "true",
            "limit": str(limit),
        }
        url = "https://de1.api.radio-browser.info/json/stations/search?" + urllib.parse.urlencode(params)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "CYRA/1.0 (media search)"})
            with urllib.request.urlopen(request, timeout=10) as response:
                rows = json.loads(response.read().decode("utf-8"))
            for row in rows if isinstance(rows, list) else []:
                if row.get("url_resolved") or row.get("url"):
                    online.append(_normalize_source(row))
        except Exception as exc:
            if clean_kind == "radio" and not saved:
                return {"ok": False, "error": f"No se pudo consultar el directorio de radios: {exc}", "sources": []}

    seen = set()
    results = []
    for item in saved + online:
        key = str(item.get("url", "")).rstrip("/").casefold()
        if not key or key in seen:
            continue
        seen.add(key)
        results.append(item)
    place = _place()
    return {
        "ok": True,
        "sources": results[:limit],
        "place": place,
        "query": clean_query,
        "kind": clean_kind,
        "external_search": clean_kind in {"all", "youtube", "stream"},
    }
