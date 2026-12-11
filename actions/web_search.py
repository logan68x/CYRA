# -*- coding: utf-8 -*-
"""
actions/web_search.py — Motor de búsqueda web avanzado para CYRA.

Capacidades:
  - Búsqueda con DuckDuckGo (ddgs) con snippets enriquecidos
  - Extracción de contenido completo de URLs individuales
  - Búsqueda de noticias recientes
  - Búsqueda de imágenes
  - Modo resumen: busca + extrae + sintetiza el contenido de los mejores resultados

Motores (en orden de prioridad):
  1. ddgs / duckduckgo_search (sin API key necesaria)
  2. googlesearch-python
  3. requests + BeautifulSoup (scraping directo HTML)
"""

from __future__ import annotations
import warnings
import re
import warnings
from datetime import datetime
from html.parser import HTMLParser

warnings.filterwarnings("ignore", category=RuntimeWarning)


class _ReadableHTMLParser(HTMLParser):
    """Extractor básico cuando BeautifulSoup todavía no está instalado."""
    _ignored = {"script", "style", "nav", "footer", "header", "aside", "noscript"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, _attrs):
        if tag.lower() in self._ignored:
            self._depth += 1

    def handle_endtag(self, tag):
        if tag.lower() in self._ignored and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if not self._depth and data.strip():
            self.parts.append(data.strip())


def _fallback_html_text(html: str) -> str:
    parser = _ReadableHTMLParser()
    parser.feed(html)
    return " ".join(parser.parts)


# ── Utilidades internas ────────────────────────────────────────────────────

def _get_ddgs():
    """Importa DDGS de la versión disponible."""
    try:
        from ddgs import DDGS
        return DDGS
    except ImportError:
        from duckduckgo_search import DDGS
        return DDGS


def _clean_text(text: str, max_len: int = 400) -> str:
    """Limpia y trunca texto extraído de la web."""
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) > max_len:
        text = text[:max_len].rsplit(' ', 1)[0] + '...'
    return text


def _fetch_page_text(url: str, max_chars: int = 2000) -> str:
    """Extrae el texto principal de una URL dada."""
    try:
        import requests

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        }
        resp = requests.get(url, headers=headers, timeout=8, allow_redirects=True)
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding or 'utf-8'

        try:
            from bs4 import BeautifulSoup
            soup = BeautifulSoup(resp.text, "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
                tag.decompose()
            content = ""
            for selector in ["article", "main", '[role="main"]', ".post-content", "#content"]:
                el = soup.select_one(selector)
                if el:
                    content = el.get_text(separator=' ', strip=True)
                    break
            if not content:
                content = soup.get_text(separator=' ', strip=True)
        except ImportError:
            content = _fallback_html_text(resp.text)

        content = re.sub(r'\s+', ' ', content).strip()
        return content[:max_chars]

    except Exception as e:
        return f"[No se pudo extraer el contenido: {e}]"


# ── Función principal ──────────────────────────────────────────────────────

def web_search(parameters: dict, player=None) -> str:
    """
    Motor de búsqueda web avanzado para CYRA.

    Parámetros:
        query   (str)  – Término de búsqueda (requerido)
        mode    (str)  – 'search' | 'news' | 'extract' | 'summary' | 'compare'
        num     (int)  – Cantidad de resultados (default: 5)
        region  (str)  – Región (default: 'wt-wt')
        url     (str)  – URL específica para mode='extract'
        items   (list) – Lista de ítems para mode='compare'
        aspect  (str)  – 'price' | 'specs' | 'reviews' para mode='compare'
    """
    query   = parameters.get("query", "").strip()
    mode    = parameters.get("mode", "search").lower().strip()
    num     = min(int(parameters.get("num", 5)), 10)
    region  = parameters.get("region", "wt-wt")
    engine  = str(parameters.get("engine") or "auto").lower().strip()
    url     = parameters.get("url", "").strip()
    items   = parameters.get("items", [])
    aspect  = parameters.get("aspect", "general")

    # ── Modo extracción directa de URL ────────────────────────────────────
    if mode == "extract" and url:
        content = _fetch_page_text(url, max_chars=3000)
        return f"Contenido extraido de {url}:\n\n{content}"

    if not query:
        return "Error: se requiere el parametro 'query' para realizar la busqueda."

    # ── Modo comparacion ──────────────────────────────────────────────────
    if mode == "compare" and items:
        aspect_txt = {"price": "precio y costo", "specs": "especificaciones tecnicas",
                      "reviews": "opiniones y reviews"}.get(aspect, "comparativa general")
        query = f"comparativa {aspect_txt}: {' vs '.join(items)}"

    # ── Modo noticias recientes ────────────────────────────────────────────
    if mode == "news":
        return _search_news(query, num, region)

    # ── Modo búsqueda estándar (con opción de resumen) ─────────────────────
    results_data = _google_search(query, num) if engine == "google" else _ddgs_search(query, num, region)

    if not results_data:
        results_data = _ddgs_search(query, num, region) if engine == "google" else _google_search(query, num)

    if not results_data:
        results_data = _scrape_ddg_html(query, num)

    # Si la consulta estricta no trajo resultados, intentar limpiando comillas y conectores
    if not results_data and ('"' in query or "'" in query or " y " in query.lower()):
        clean_query = re.sub(r'["\']', '', query)
        clean_query = re.sub(r'\b(y|e|o|con|de|del|la|el|los|las)\b', ' ', clean_query, flags=re.IGNORECASE)
        clean_query = re.sub(r'\s+', ' ', clean_query).strip()

        if clean_query and clean_query != query:
            results_data = _ddgs_search(clean_query, num, region)
            if not results_data:
                results_data = _scrape_ddg_html(clean_query, num)

    if not results_data:
        return (
            f"No encontré resultados web específicos para '{query}'. "
            "Por favor intente reformular los términos de búsqueda."
        )

    if mode == "research":
        source_blocks = []
        sources = []
        for result in results_data[:5]:
            href = str(result.get("href") or "").strip()
            title = str(result.get("title") or "Fuente").strip()
            body = str(result.get("body") or "").strip()
            extracted = _fetch_page_text(href, max_chars=3500) if href else ""
            source_blocks.append(f"FUENTE: {title}\nURL: {href}\nCONTENIDO: {extracted or body}")
            if href:
                sources.append({"title": title, "url": href})
        synthesis_prompt = (
            "Redacta en español un resumen verificable de esta investigación. Separa: Resumen ejecutivo, "
            "Hallazgos, Coincidencias o desacuerdos, Riesgos/limitaciones y Conclusión. Cita las URLs "
            "junto a cada afirmación importante y no inventes datos.\n\n"
            f"CONSULTA: {query}\n\n" + "\n\n".join(source_blocks)
        )
        try:
            from core.ai_router import route_request
            summary = route_request(synthesis_prompt, task_type="analysis", max_tokens=1800)
        except Exception as exc:
            summary = f"No se pudo sintetizar con un modelo: {exc}\n\n" + "\n\n".join(source_blocks)
        bibliography = "\n".join(f"- [{item['title']}]({item['url']})" for item in sources)
        content = f"{summary}\n\n## Fuentes\n{bibliography}\n"
        note = None
        if bool(parameters.get("save_to_obsidian", False)):
            try:
                from actions.obsidian_brain import create_or_update_note
                safe_query = re.sub(r"[^\w\sáéíóúñÁÉÍÓÚÑ-]", "", query, flags=re.UNICODE).strip()[:80]
                note = create_or_update_note(
                    str(parameters.get("title") or f"Investigación - {safe_query}"),
                    content,
                    folder=str(parameters.get("obsidian_folder") or "05-Knowledge/Web Research"),
                    tags=["cyra", "investigación-web", datetime.now().strftime("%Y-%m")],
                )
            except Exception as exc:
                note = {"ok": False, "error": str(exc)}
        if note:
            content += f"\nObsidian: {note.get('path') if note.get('ok') else note.get('error')}"
        return content

    # ── Modo summary: extrae el contenido del primer resultado ───────────
    if mode == "summary" and results_data:
        first_url = results_data[0].get("href", "")
        summary_lines = [f"Resumen de busqueda: {query}\n"]

        for r in results_data[:3]:
            summary_lines.append(
                f"Fuente: {r.get('title', 'Web')}\n"
                f"{r.get('body', '')}\n"
                f"Enlace: {r.get('href', '')}\n"
            )

        if first_url:
            extra = _fetch_page_text(first_url, max_chars=1500)
            if extra and not extra.startswith("[No se pudo"):
                summary_lines.append(f"\nContenido detallado del primer resultado:\n{extra}")

        return "\n".join(summary_lines)

    # ── Formato estándar ──────────────────────────────────────────────────
    import urllib.parse

    lines = [f"Resultados de búsqueda web para: {query}\n"]
    for i, r in enumerate(results_data, 1):
        title = r.get("title", "Resultado")
        body  = _clean_text(r.get("body", ""), 300)
        href  = r.get("href", "")

        # Des-encapsular redirecciones de DuckDuckGo si aplican
        if "uddg=" in href:
            try:
                href = urllib.parse.unquote(href.split("uddg=")[1].split("&")[0])
            except Exception:
                pass
        elif href.startswith("//"):
            href = "https:" + href

        lines.append(f"{i}. {title}\n   {body}\n   Enlace: {href}")

    return "\n\n".join(lines)


# ── Motores de búsqueda ────────────────────────────────────────────────────

def _ddgs_search(query: str, num: int, region: str) -> list[dict]:
    try:
        DDGS = _get_ddgs()
        with DDGS() as ddgs:
            results = list(ddgs.text(query, region=region, max_results=num))
        return results if results else []
    except Exception:
        return []


def _ddgs_news(query: str, num: int, region: str) -> list[dict]:
    try:
        DDGS = _get_ddgs()
        with DDGS() as ddgs:
            results = list(ddgs.news(query, region=region, max_results=num))
        return results if results else []
    except Exception:
        return []


def _google_search(query: str, num: int) -> list[dict]:
    try:
        from googlesearch import search as g_search
        results = []
        for url in g_search(query, num_results=num, lang="es"):
            results.append({"title": url, "body": "", "href": url})
        return results
    except Exception:
        return []


def _scrape_ddg_html(query: str, num: int) -> list[dict]:
    try:
        import requests
        from bs4 import BeautifulSoup

        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0"}
        url = f"https://html.duckduckgo.com/html/?q={requests.utils.quote(query)}"
        resp = requests.get(url, headers=headers, timeout=7)
        soup = BeautifulSoup(resp.text, "html.parser")

        results = []
        for res in soup.select(".result", limit=num):
            title_el = res.select_one(".result__title a")
            snippet_el = res.select_one(".result__snippet")
            url_el = res.select_one(".result__url")

            title   = title_el.get_text(strip=True) if title_el else "Resultado"
            snippet = snippet_el.get_text(strip=True) if snippet_el else ""
            href    = title_el.get("href", "") if title_el else (url_el.get_text(strip=True) if url_el else "")

            if title or snippet:
                results.append({"title": title, "body": snippet, "href": href})

        return results
    except Exception:
        return []


def _search_news(query: str, num: int, region: str) -> str:
    """Busca noticias recientes sobre el query dado."""
    news = _ddgs_news(query, num, region)
    if not news:
        return _search_news_fallback(query, num)

    lines = [f"Noticias recientes sobre: {query}\n"]
    for i, n in enumerate(news, 1):
        title  = n.get("title", "Noticia")
        body   = _clean_text(n.get("body", ""), 250)
        source = n.get("source", "")
        date   = n.get("date", "")
        url    = n.get("url", "")
        meta   = f"{source} | {date}" if source else date
        lines.append(f"{i}. {title}\n   {body}\n   {meta}\n   Enlace: {url}")

    return "\n\n".join(lines)


def _search_news_fallback(query: str, num: int) -> str:
    results = _ddgs_search(f"{query} noticias recientes", num, "wt-wt")
    if not results:
        return f"No encontre noticias recientes sobre '{query}' en este momento."

    lines = [f"Resultados de busqueda de noticias: {query}\n"]
    for i, r in enumerate(results, 1):
        lines.append(
            f"{i}. {r.get('title', 'Noticia')}\n"
            f"   {_clean_text(r.get('body', ''), 250)}\n"
            f"   Enlace: {r.get('href', '')}"
        )
    return "\n\n".join(lines)
