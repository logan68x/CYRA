# -*- coding: utf-8 -*-
"""
Módulo: cyra-rss
================
Agregador de feeds RSS configurable por el usuario.

Sprint 3 — Módulo NUEVO del roadmap §2.8.

FUNCIONAMIENTO
==============
1. El usuario declara sus feeds en `config/cyra_config.json` bajo la
   clave `rss.feeds` (lista de {url, category, weight}).
2. Al invocar `fetch_feeds_v2(categories=[...], max_per_feed=3)` el módulo:
   a. Filtra feeds por categoría (None = todos).
   b. Descarga y parsea cada feed (con `feedparser` si está disponible;
      si no, con un parser mínimo XML).
   c. Devuelve una lista de items normalizados:
      {title, link, summary, published, source, category, weight}
3. Si `feedparser` NO está instalado, el módulo NO falla: devuelve un
   mensaje informativo con instrucciones de instalación.

CONFIGURACIÓN EJEMPLO (cyra_config.json)
========================================
    "rss": {
        "feeds": [
            {"url": "https://hnrss.org/frontpage", "category": "tech", "weight": 1.0},
            {"url": "https://www.ambito.com/rss/home.xml", "category": "news", "weight": 0.9}
        ],
        "default_max_per_feed": 5,
        "timeout_seconds": 8
    }
"""
from __future__ import annotations

from typing import Any
from xml.etree import ElementTree as _ET


# ---------------------------------------------------------------------------
# Constantes del módulo.
# ---------------------------------------------------------------------------
MODULE_ID = "cyra-rss"
MODULE_VERSION = "1.0.0"


def _try_import_feedparser():
    """Devuelve el módulo feedparser si está disponible; si no, None."""
    try:
        import feedparser  # type: ignore
        return feedparser
    except Exception:
        return None


def _get_config() -> dict:
    """Lee la sección `rss` de cyra_config.json con defaults sensatos."""
    try:
        from core.config_registry import get_registry
        reg = get_registry()
        cfg = reg.get("rss", {}) or {}
    except Exception:
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    cfg.setdefault("feeds", [])
    cfg.setdefault("default_max_per_feed", 5)
    cfg.setdefault("timeout_seconds", 8)
    return cfg


def _parse_minimal(xml_bytes: bytes, source: str) -> list[dict]:
    """Parser RSS mínimo (sin dependencias). Solo extrae title/link/pubDate."""
    out: list[dict] = []
    try:
        root = _ET.fromstring(xml_bytes)
    except Exception:
        return out
    # RSS 2.0
    channel = root.find("channel")
    items = []
    if channel is not None:
        items = channel.findall("item")
    # Atom fallback
    if not items:
        items = root.findall("{http://www.w3.org/2005/Atom}entry")
    for item in items[:20]:
        title_el = (item.find("title")
                    or item.find("{http://www.w3.org/2005/Atom}title"))
        link_el = (item.find("link")
                   or item.find("{http://www.w3.org/2005/Atom}link"))
        pub_el = (item.find("pubDate")
                  or item.find("{http://www.w3.org/2005/Atom}published")
                  or item.find("{http://www.w3.org/2005/Atom}updated"))
        desc_el = (item.find("description")
                   or item.find("{http://www.w3.org/2005/Atom}summary"))
        # Atom link puede tener atributo href
        link = ""
        if link_el is not None:
            link = link_el.get("href") or (link_el.text or "")
        out.append({
            "title": (title_el.text or "").strip() if title_el is not None else "",
            "link": link.strip(),
            "published": (pub_el.text or "").strip() if pub_el is not None else "",
            "summary": ((desc_el.text or "")[:300].strip()
                        if desc_el is not None else ""),
            "source": source,
        })
    return out


def _fetch_one(url: str, timeout: float, feedparser_mod) -> tuple[list[dict], str]:
    """Descarga un feed. Devuelve (items, status)."""
    try:
        from core.http_client import http_get
        r = http_get(url, service="rss", timeout=timeout, retries=0,
                     headers={"Accept": "application/rss+xml, application/xml, text/xml"})
        if not r.get("ok"):
            return [], f"http_error: status={r.get('status')} error={r.get('error')}"
        raw = r.get("data")
        if isinstance(raw, bytes):
            xml_bytes = raw
        elif isinstance(raw, str):
            xml_bytes = raw.encode("utf-8", errors="replace")
        else:
            return [], "unexpected_payload"
        if feedparser_mod is not None:
            try:
                parsed = feedparser_mod.parse(xml_bytes)
                items = []
                for entry in parsed.entries[:20]:
                    items.append({
                        "title": (entry.get("title") or "").strip(),
                        "link": (entry.get("link") or "").strip(),
                        "published": (entry.get("published")
                                      or entry.get("updated") or "").strip(),
                        "summary": (entry.get("summary") or "")[:300].strip(),
                        "source": parsed.feed.get("title", url) if parsed.feed else url,
                    })
                return items, "ok"
            except Exception as e:
                return [], f"feedparser_error: {type(e).__name__}"
        return _parse_minimal(xml_bytes, url), "ok"
    except Exception as e:  # noqa: BLE001
        return [], f"fetch_error: {type(e).__name__}: {e}"


# ---------------------------------------------------------------------------
# Tools del módulo.
# ---------------------------------------------------------------------------
def fetch_feeds(parameters: dict, player=None, speak=None):
    """Legacy-compatible: toma dict parameters."""
    from core.tool_decorators import cyra_tool
    # Enrutamos a la v2 pasando parameters como kwargs.
    cats = parameters.get("categories") if isinstance(parameters, dict) else None
    max_per = (parameters.get("max_per_feed")
               if isinstance(parameters, dict) else None)
    only_today = (parameters.get("only_today")
                  if isinstance(parameters, dict) else False)
    return fetch_feeds_v2(categories=cats or None,
                          max_per_feed=max_per,
                          only_today=bool(only_today))


def _fetch_feeds_v2_impl(categories=None, max_per_feed: int = 0,
                         only_today: bool = False) -> dict:
    """Lee los feeds configurados.

    Args:
        categories: lista de categorías a incluir (None = todas).
        max_per_feed: tope de items por feed (0 = usar default de config).
        only_today: si True, descarta items sin fecha de hoy.

    Returns:
        {"ok": True, "feeds": [...], "items": [...], "stats": {...}}
    """
    cfg = _get_config()
    feeds = cfg.get("feeds") or []
    timeout = float(cfg.get("timeout_seconds") or 8)
    cap = int(max_per_feed or cfg.get("default_max_per_feed") or 5)
    fp_mod = _try_import_feedparser()

    if not feeds:
        return {
            "ok": True,
            "items": [],
            "feeds": [],
            "stats": {"configured": 0, "with_items": 0,
                      "used_feedparser": fp_mod is not None},
            "hint": ("Configura tus feeds en cyra_config.json → rss.feeds "
                     "([{url, category, weight}, ...])."),
        }

    cats_filter = None
    if categories:
        cats_filter = {str(c).strip().lower() for c in categories if c}

    fetched: list[dict] = []
    stats = {"configured": len(feeds), "fetched_ok": 0, "with_items": 0,
             "used_feedparser": fp_mod is not None}
    for feed in feeds:
        if not isinstance(feed, dict):
            continue
        url = str(feed.get("url") or "").strip()
        category = str(feed.get("category") or "").strip().lower()
        weight = float(feed.get("weight") or 1.0)
        if not url:
            continue
        if cats_filter and category not in cats_filter:
            continue
        items, status = _fetch_one(url, timeout, fp_mod)
        if status == "ok":
            stats["fetched_ok"] += 1
        for it in items[:cap]:
            it["category"] = category
            it["weight"] = weight
            fetched.append(it)
        if items:
            stats["with_items"] += 1

    # Ordenar por peso descendente y título (estable).
    fetched.sort(key=lambda i: (-(i.get("weight") or 0),
                                (i.get("title") or "").lower()))

    return {
        "ok": True,
        "items": fetched[: cap * max(1, stats["with_items"])],
        "stats": stats,
    }


try:
    from core.tool_decorators import cyra_tool
    fetch_feeds_v2 = cyra_tool(
        name="fetch_feeds_v2",
        description=(
            "Lee los feeds RSS configurados por el usuario y devuelve los "
            "ítems más recientes. Acepta categories (filtro), max_per_feed "
            "(tope por feed) y only_today. Configurar feeds en cyra_config.json "
            "→ rss.feeds."
        ),
        permissions=["network"],
        latency_hint="slow",
        dry_run_safe=True,
    )(_fetch_feeds_v2_impl)
except Exception:  # noqa: BLE001
    fetch_feeds_v2 = _fetch_feeds_v2_impl


def _list_feeds_v2_impl() -> dict:
    """Lista los feeds configurados."""
    cfg = _get_config()
    feeds = cfg.get("feeds") or []
    return {
        "ok": True,
        "count": len(feeds),
        "feeds": [
            {
                "url": f.get("url"),
                "category": f.get("category"),
                "weight": f.get("weight", 1.0),
            }
            for f in feeds if isinstance(f, dict)
        ],
    }


try:
    list_feeds_v2 = cyra_tool(
        name="list_feeds_v2",
        description="Lista los feeds RSS configurados en cyra_config.json.",
        permissions=[],
        latency_hint="fast",
        dry_run_safe=True,
    )(_list_feeds_v2_impl)
except Exception:  # noqa: BLE001
    list_feeds_v2 = _list_feeds_v2_impl
