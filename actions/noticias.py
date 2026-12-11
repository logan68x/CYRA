"""noticias.py — Obtiene noticias recientes por país y categoría desde Google News RSS.

Categorías soportadas: general, deportes, finanzas, tecnologia.
Se usa el código ISO alpha-2 del país (el mismo que entrega el mapa: CO, US, FR...).
Incluye carga lazy de imágenes og:image desde los artículos reales.
"""
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import re
import json
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

# Mapeo de nuestras categorías a los "topics" de Google News
_TOPICS = {
    "deportes": "SPORTS",
    "finanzas": "BUSINESS",
    "tecnologia": "TECHNOLOGY",
    "general": None,  # portada / titulares principales
}

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

_OG_RE = re.compile(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', re.IGNORECASE)
_OG_RE2 = re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', re.IGNORECASE)

BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
NEWS_CONFIG_PATH = BASE_DIR / "config" / "news_intelligence.json"
NEWS_CACHE_PATH = BASE_DIR / "config" / "news_briefing_cache.json"

_DEFAULT_PREFERENCES = {
    "country": "AR",
    "interests": ["inteligencia artificial", "tecnología", "economía", "seguridad", "ciencia"],
    "muted_topics": [],
    "sources": [],
}

_CATEGORY_KEYWORDS = {
    "general": [],
    "tecnologia": ["tecnología", "technology", "inteligencia artificial", " ia ", "ai", "software", "ciber", "digital"],
    "finanzas": ["economía", "mercado", "finanzas", "inflación", "dólar", "acciones", "business", "economy"],
    "deportes": ["deporte", "fútbol", "tenis", "liga", "selección", "sports", "football"],
}


def _clean_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return re.sub(r"\s+", " ", text).strip()


def load_news_preferences() -> dict:
    result = dict(_DEFAULT_PREFERENCES)
    result["interests"] = list(_DEFAULT_PREFERENCES["interests"])
    result["muted_topics"] = []
    result["sources"] = []
    try:
        stored = json.loads(NEWS_CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(stored, dict):
            result.update({k: stored[k] for k in result if k in stored})
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    result["country"] = str(result.get("country") or "AR").upper()[:2]
    result["interests"] = [str(x).strip() for x in result.get("interests", []) if str(x).strip()][:20]
    result["muted_topics"] = [str(x).strip() for x in result.get("muted_topics", []) if str(x).strip()][:20]
    result["sources"] = [x for x in result.get("sources", []) if isinstance(x, dict)]
    return result


def save_news_preferences(country: str = "AR", interests=None, muted_topics=None) -> dict:
    prefs = load_news_preferences()
    cc = str(country or prefs["country"]).strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", cc):
        raise ValueError("El país debe indicarse con un código ISO de dos letras, por ejemplo AR.")
    prefs["country"] = cc
    if interests is not None:
        prefs["interests"] = [str(x).strip() for x in interests if str(x).strip()][:20]
    if muted_topics is not None:
        prefs["muted_topics"] = [str(x).strip() for x in muted_topics if str(x).strip()][:20]
    _write_news_preferences(prefs)
    return prefs


def _write_news_preferences(prefs: dict) -> None:
    NEWS_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    NEWS_CONFIG_PATH.write_text(json.dumps(prefs, ensure_ascii=False, indent=2), encoding="utf-8")


def add_news_source(name: str, url: str) -> dict:
    name = str(name or "").strip()
    url = str(url or "").strip()
    parsed = urllib.parse.urlparse(url)
    if not name:
        raise ValueError("Ingresá el nombre del diario o fuente.")
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Ingresá una dirección RSS válida que comience con http:// o https://.")
    prefs = load_news_preferences()
    source = {"id": uuid.uuid4().hex[:12], "name": name[:80], "url": url, "enabled": True}
    prefs["sources"] = [s for s in prefs["sources"] if s.get("url") != url]
    prefs["sources"].append(source)
    _write_news_preferences(prefs)
    return source


def update_news_source(source_id: str, enabled: bool) -> dict | None:
    prefs = load_news_preferences()
    found = None
    for source in prefs["sources"]:
        if source.get("id") == source_id:
            source["enabled"] = bool(enabled)
            found = source
            break
    if found:
        _write_news_preferences(prefs)
    return found


def remove_news_source(source_id: str) -> bool:
    prefs = load_news_preferences()
    sources = [s for s in prefs["sources"] if s.get("id") != source_id]
    if len(sources) == len(prefs["sources"]):
        return False
    prefs["sources"] = sources
    _write_news_preferences(prefs)
    return True


# Idioma (hl) y ceid por país, para que Google News devuelva la EDICIÓN LOCAL de
# cada país en su idioma. Sin esto, todos los países salían en es-419 y devolvían
# noticias mezcladas o genéricas en vez de las locales.
_COUNTRY_LANG = {
    "US": "en-US", "GB": "en-GB", "CA": "en-CA", "AU": "en-AU", "IE": "en-IE",
    "NZ": "en-NZ", "IN": "en-IN", "ZA": "en-ZA",
    "CO": "es-419", "MX": "es-419", "AR": "es-419", "CL": "es-419", "PE": "es-419",
    "VE": "es-419", "EC": "es-419", "BO": "es-419", "PY": "es-419", "UY": "es-419",
    "CR": "es-419", "PA": "es-419", "GT": "es-419", "HN": "es-419", "NI": "es-419",
    "SV": "es-419", "DO": "es-419", "PR": "es-419", "CU": "es-419",
    "ES": "es-ES",
    "BR": "pt-BR", "PT": "pt-PT",
    "FR": "fr-FR", "BE": "fr-BE", "CH": "de-CH",
    "DE": "de-DE", "AT": "de-AT",
    "IT": "it-IT",
    "NL": "nl-NL", "RU": "ru-RU", "JP": "ja-JP", "KR": "ko-KR",
    "CN": "zh-CN", "TW": "zh-TW", "HK": "zh-HK",
    "SA": "ar-SA", "AE": "ar-AE", "EG": "ar-EG",
    "TR": "tr-TR", "PL": "pl-PL", "SE": "sv-SE", "NO": "no-NO", "DK": "da-DK",
    "FI": "fi-FI", "GR": "el-GR", "IL": "he-IL", "TH": "th-TH", "ID": "id-ID",
    "VN": "vi-VN", "PH": "en-PH", "MY": "ms-MY", "UA": "uk-UA", "CZ": "cs-CZ",
    "RO": "ro-RO", "HU": "hu-HU",
}


def _build_url(country_code: str, category: str) -> str:
    cc = (country_code or "US").upper()
    topic = _TOPICS.get((category or "general").lower())
    # Usar el idioma local del país para obtener SUS noticias, no genéricas.
    hl = _COUNTRY_LANG.get(cc, "en-US")
    lang = f"hl={hl}&gl={cc}&ceid={cc}:{hl.split('-')[0]}"
    if topic:
        return f"https://news.google.com/rss/headlines/section/topic/{topic}?{lang}"
    return f"https://news.google.com/rss?{lang}"


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _decode_google_news_url(article_url: str) -> str | None:
    """Decodifica una URL de Google News para obtener la URL real del artículo."""
    try:
        m = re.search(r"/articles/([^?/]+)", article_url)
        if not m:
            return None
        art_id = m.group(1)
        req = urllib.request.Request(article_url, headers={"User-Agent": _UA})
        html = urllib.request.urlopen(req, timeout=6).read().decode("utf-8", "replace")
        sig = re.search(r'data-n-a-sg="([^"]+)"', html)
        ts = re.search(r'data-n-a-ts="([^"]+)"', html)
        if not (sig and ts):
            return None
        sig_val, ts_val = sig.group(1), ts.group(1)
        payload = [
            "Fbv4je",
            json.dumps(["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1,
                "US:en", None, 1, None, None, None, None, None, 0, 1],
                "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
                art_id, int(ts_val), sig_val]),
        ]
        body = "f.req=" + urllib.parse.quote(json.dumps([[payload]]))
        req2 = urllib.request.Request(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute",
            data=body.encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                     "User-Agent": _UA})
        resp = urllib.request.urlopen(req2, timeout=6).read().decode("utf-8", "replace")
        if "garturlres" in resp:
            m2 = re.search(r'(https?://[^"\\]+)', resp.split("garturlres")[1])
            if m2:
                return m2.group(1)
    except Exception:
        pass
    return None


def fetch_og_image(google_link: str) -> str:
    """Obtiene la imagen og:image de un artículo de Google News. Para uso lazy."""
    try:
        real_url = _decode_google_news_url(google_link)
        if not real_url:
            return ""
        req = urllib.request.Request(real_url, headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = resp.read(50000).decode("utf-8", "replace")
        m = _OG_RE.search(data)
        if not m:
            m = _OG_RE2.search(data)
        if m:
            return m.group(1)
    except Exception:
        pass
    return ""


def _traducir_a_es(textos: list, src_lang: str) -> list:
    """Traduce una lista de títulos al español usando el endpoint gratuito de Google
    Translate. Si el idioma origen ya es español o falla, devuelve los originales."""
    if not textos:
        return textos
    if src_lang.startswith("es"):
        return textos  # ya está en español
    resultado = list(textos)
    # Traducir en lotes usando '\n' como separador para minimizar llamadas.
    joined = "\n".join(textos)
    try:
        params = urllib.parse.urlencode({
            "client": "gtx",
            "sl": src_lang.split("-")[0],  # idioma origen (auto si vacío)
            "tl": "es",
            "dt": "t",
            "q": joined,
        })
        url = f"https://translate.googleapis.com/translate_a/single?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        # data[0] es una lista de segmentos traducidos; los unimos y volvemos a separar.
        traducido = "".join(seg[0] for seg in data[0] if seg and seg[0])
        partes = traducido.split("\n")
        if len(partes) == len(textos):
            resultado = [p.strip() for p in partes]
    except Exception:
        pass
    return resultado


def obtener_noticias(country_code: str, category: str = "general", limit: int = 15) -> list:
    """Devuelve una lista de noticias [{title, link, source, date}] del país y categoría.

    Las noticias son de la EDICIÓN LOCAL del país, pero los títulos se traducen al
    español para que siempre sean legibles (aunque la fuente sea en otro idioma).
    """
    cc = (country_code or "US").upper()
    src_lang = _COUNTRY_LANG.get(cc, "en-US")
    url = _build_url(country_code, category)
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=8) as resp:
        data = resp.read()

    root = ET.fromstring(data)
    items = []
    for item in root.iter("item"):
        title = ""
        link = ""
        date = ""
        source = ""
        for child in item:
            tag = _strip_ns(child.tag)
            if tag == "title":
                title = (child.text or "").strip()
            elif tag == "link":
                link = (child.text or "").strip()
            elif tag == "pubDate":
                date = (child.text or "").strip()
            elif tag == "source":
                source = (child.text or "").strip()

        # Google News suele formatear el título como "Titular - Fuente"
        if not source and " - " in title:
            partes = title.rsplit(" - ", 1)
            if len(partes) == 2:
                title, source = partes[0].strip(), partes[1].strip()
        elif source and title.endswith(f" - {source}"):
            title = title[: -(len(source) + 3)].strip()

        if title and link:
            items.append({"title": title, "link": link, "source": source, "date": date})
        if len(items) >= limit:
            break

    # Traducir los títulos al español si el país no es hispanohablante.
    if items and not src_lang.startswith("es"):
        titulos = [it["title"] for it in items]
        traducidos = _traducir_a_es(titulos, src_lang)
        for it, tr in zip(items, traducidos):
            if tr:
                it["title"] = tr

    return items


def _fetch_custom_feed(source: dict, limit: int = 12) -> list[dict]:
    source_url = str(source.get("url", ""))
    req = urllib.request.Request(source_url, headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=8) as response:
        raw = response.read(2 * 1024 * 1024)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        # Si el usuario pegó la portada del diario, descubrir su RSS/Atom.
        html = raw[:300000].decode("utf-8", "replace")
        feed_url = ""
        for tag in re.findall(r"<link\b[^>]*>", html, re.IGNORECASE):
            if not re.search(r"application/(?:rss|atom)\+xml", tag, re.IGNORECASE):
                continue
            match = re.search(r"href=[\"']([^\"']+)", tag, re.IGNORECASE)
            if match:
                feed_url = urllib.parse.urljoin(source_url, match.group(1))
                break
        if not feed_url:
            raise ValueError("La página no publica una fuente RSS/Atom detectable.")
        req = urllib.request.Request(feed_url, headers={"User-Agent": _UA})
        with urllib.request.urlopen(req, timeout=8) as response:
            root = ET.fromstring(response.read(2 * 1024 * 1024))
    entries = [node for node in root.iter() if _strip_ns(node.tag) in ("item", "entry")]
    results = []
    for entry in entries[:limit]:
        values = {"title": "", "link": "", "date": "", "summary": ""}
        for child in entry:
            tag = _strip_ns(child.tag).lower()
            if tag == "title":
                values["title"] = _clean_text("".join(child.itertext()))
            elif tag == "link":
                values["link"] = (child.text or child.attrib.get("href") or "").strip()
            elif tag in ("pubdate", "published", "updated", "date"):
                values["date"] = _clean_text(child.text or "")
            elif tag in ("description", "summary", "content"):
                values["summary"] = _clean_text("".join(child.itertext()))[:320]
        if values["title"] and values["link"]:
            values.update({"source": str(source.get("name") or "Fuente propia"), "custom_source": True})
            results.append(values)
    return results


def _publication_age_hours(value: str) -> float | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except Exception:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except Exception:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds() / 3600)


def _normal_key(title: str) -> str:
    text = re.sub(r"[^a-z0-9áéíóúüñ ]", "", str(title or "").lower())
    return " ".join(text.split()[:14])


def _rank_item(item: dict, prefs: dict, category: str) -> dict | None:
    searchable = f" {item.get('title', '')} {item.get('summary', '')} ".lower()
    muted = [topic for topic in prefs.get("muted_topics", []) if topic.lower() in searchable]
    if muted:
        return None

    matches = [topic for topic in prefs.get("interests", []) if topic.lower() in searchable]
    category_matches = [word for word in _CATEGORY_KEYWORDS.get(category, []) if word.lower() in searchable]
    age = _publication_age_hours(str(item.get("date", "")))
    recency = 10
    if age is not None:
        recency = 34 if age <= 3 else 28 if age <= 12 else 21 if age <= 24 else 13 if age <= 72 else 6
    score = 38 + recency + min(24, len(matches) * 10) + min(10, len(category_matches) * 3)
    if item.get("custom_source"):
        score += 8
    if any(word in searchable for word in ("urgente", "último momento", "breaking", "anuncia", "aprobó", "crisis")):
        score += 5
    score = max(35, min(98, score))

    reasons = []
    if matches:
        reasons.append("coincide con " + ", ".join(matches[:2]))
    if age is not None and age <= 24:
        reasons.append("publicada recientemente")
    if item.get("custom_source"):
        reasons.append("fuente elegida por usted")
    if not reasons:
        reasons.append("impacto informativo y actualidad")

    ranked = dict(item)
    ranked.update({
        "relevance": score,
        "priority": "CRÍTICA" if score >= 88 else "ALTA" if score >= 72 else "MEDIA",
        "reason": " · ".join(reasons),
        "age_hours": round(age, 1) if age is not None else None,
    })
    return ranked


def obtener_briefing(country_code: str = "", category: str = "personalizado", limit: int = 18) -> dict:
    """Combina fuentes globales y propias, elimina duplicados y calcula relevancia."""
    prefs = load_news_preferences()
    cc = (country_code or prefs.get("country") or "AR").upper()
    category = str(category or "personalizado").lower()
    categories = ["general", "tecnologia", "finanzas"] if category == "personalizado" else [category]
    tasks = []
    items: list[dict] = []
    errors = []
    enabled_sources = [source for source in prefs.get("sources", []) if source.get("enabled", True)]

    with ThreadPoolExecutor(max_workers=max(1, min(6, len(categories) + len(enabled_sources)))) as pool:
        for cat in categories:
            tasks.append(("google", pool.submit(obtener_noticias, cc, cat, 12)))
        for source in enabled_sources:
            tasks.append((source.get("name", "Fuente propia"), pool.submit(_fetch_custom_feed, source, 12)))
        for label, future in tasks:
            try:
                items.extend(future.result())
            except Exception as exc:
                errors.append(f"{label}: {exc}")

    unique = []
    seen = set()
    for item in items:
        key = _normal_key(item.get("title", ""))
        if not key or key in seen:
            continue
        seen.add(key)
        ranked = _rank_item(item, prefs, category if category != "personalizado" else "general")
        if ranked:
            unique.append(ranked)

    unique.sort(key=lambda value: (
        value.get("relevance", 0),
        -(value.get("age_hours") if value.get("age_hours") is not None else 9999),
    ), reverse=True)
    # Diversidad: en las primeras posiciones no repetir una fuente si hay alternativas.
    diverse, deferred, used_sources = [], [], set()
    for item in unique:
        source = item.get("source") or "Sin fuente"
        if source in used_sources and len(diverse) < 8:
            deferred.append(item)
        else:
            diverse.append(item)
            used_sources.add(source)
    selected = (diverse + deferred)[:max(1, min(int(limit), 40))]
    generated_at = datetime.now().astimezone().isoformat(timespec="minutes")
    cached = False
    if selected:
        try:
            NEWS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            NEWS_CACHE_PATH.write_text(json.dumps({
                "country": cc, "category": category,
                "generated_at": generated_at,
                "news": selected,
            }, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    else:
        try:
            saved = json.loads(NEWS_CACHE_PATH.read_text(encoding="utf-8"))
            if saved.get("country") == cc and saved.get("category") == category and isinstance(saved.get("news"), list):
                selected = saved["news"][:max(1, min(int(limit), 40))]
                cached = bool(selected)
                generated_at = str(saved.get("generated_at") or generated_at)
        except (FileNotFoundError, json.JSONDecodeError):
            pass

    top = selected[:5]
    if top:
        intro = "Briefing de inteligencia guardado" if cached else "Briefing de inteligencia"
        speech = [f"{intro}. Seleccioné {len(top)} noticias relevantes."]
        for index, item in enumerate(top, 1):
            speech.append(f"Noticia {index}. {item.get('title')}. Fuente: {item.get('source') or 'no indicada'}.")
        speech.append("Puedo ampliar cualquiera de estas noticias cuando usted lo desee.")
        spoken = " ".join(speech)
    else:
        spoken = "No pude encontrar noticias recientes para preparar el briefing."

    return {
        "country": cc,
        "category": category,
        "generated_at": generated_at,
        "news": selected,
        "speech": spoken,
        "source_count": len({item.get("source") for item in selected if item.get("source")}),
        "custom_source_count": len(enabled_sources),
        "partial_errors": len(errors),
        "cached": cached,
    }
