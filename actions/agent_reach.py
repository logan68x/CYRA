"""Read-only AgentReach bridge for CYRA.

AgentReach is installed in Hermes' virtual environment, which is not
necessarily the interpreter running CYRA.  This bridge deliberately invokes
that environment as a child process and exposes only a small allow-list of
read operations.  It never uses ``shell=True`` and never accepts arbitrary
commands.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urljoin


_MAX_OUTPUT_CHARS = 24_000
_DEFAULT_TIMEOUT = 45
_HERMES_BIN = (
    Path.home()
    / "AppData"
    / "Local"
    / "hermes"
    / "hermes-agent"
    / "venv"
    / "Scripts"
)
_CONTEXT_FILE = Path(__file__).resolve().parent.parent / "storage" / "agent_reach_context.json"
_CONTEXT_LOCK = threading.Lock()
_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]{2,240})\]\((https?://[^)\s]+|/[^)\s]+)\)")
_TITLED_LINK_RE = re.compile(r'\[[^\]]*\]\((https?://[^)\s]+|/[^)\s]+)\s+"([^"]{2,240})"\)')
_MEDIA_URL_RE = re.compile(r"\.(?:avif|gif|jpe?g|png|svg|webp)(?:[?#]|$)", re.IGNORECASE)
_QUERY_STOPWORDS = {
    "a", "al", "algo", "amplia", "ampliar", "de", "del", "el", "en",
    "esa", "ese", "esta", "este", "la", "las", "lo", "los", "me",
    "noticia", "por", "que", "quiero", "sobre", "un", "una", "y",
}


def _find_executable(name: str, env_name: str) -> str | None:
    configured = str(os.environ.get(env_name, "")).strip()
    windows_name = name if name.lower().endswith(".exe") else f"{name}.exe"
    # Prefer Hermes because that is where AgentReach and its dependencies are
    # installed.  A packaged CYRA may expose a different Python on PATH.
    candidates = [configured, str(_HERMES_BIN / windows_name), shutil.which(name)]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate))
    return None


def _run(command: list[str], *, timeout: int = _DEFAULT_TIMEOUT) -> subprocess.CompletedProcess[str]:
    child_env = os.environ.copy()
    child_env["PYTHONUTF8"] = "1"
    child_env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
        env=child_env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _failure(completed: subprocess.CompletedProcess[str], operation: str) -> dict[str, Any]:
    detail = (completed.stderr or completed.stdout or "sin detalles").strip()
    return {
        "ok": False,
        "operation": operation,
        "error": detail[:2000],
        "exit_code": completed.returncode,
    }


def _extract_links(content: str, base_url: str) -> list[dict[str, str]]:
    links: list[dict[str, str]] = []
    seen: set[str] = set()

    def _append(label: str, href: str) -> None:
        absolute = urljoin(base_url, href.rstrip(".,;"))
        clean_label = re.sub(r"\s+", " ", label).strip()
        if (
            absolute in seen
            or _MEDIA_URL_RE.search(absolute)
            or clean_label.casefold().startswith("image ")
        ):
            return
        seen.add(absolute)
        links.append({"title": clean_label, "url": absolute})

    # News sites often emit an empty Markdown link whose useful label lives in
    # the optional title attribute. Parse those before ordinary links.
    for href, title in _TITLED_LINK_RE.findall(content or ""):
        _append(title, href)
    for label, href in _MARKDOWN_LINK_RE.findall(content or ""):
        _append(label, href)
    return links[:250]


def _save_read_context(url: str, content: str, query: str = "") -> list[dict[str, str]]:
    links = _extract_links(content, url)
    payload = {
        "url": url,
        "content": content[:_MAX_OUTPUT_CHARS],
        "query": query or "",
        "links": links,
    }
    with _CONTEXT_LOCK:
        _CONTEXT_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary = _CONTEXT_FILE.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        temporary.replace(_CONTEXT_FILE)
    return links


def _load_read_context() -> dict[str, Any]:
    with _CONTEXT_LOCK:
        try:
            return json.loads(_CONTEXT_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}


def _python() -> str | None:
    return _find_executable("python", "CYRA_AGENT_REACH_PYTHON")


def _doctor() -> dict[str, Any]:
    executable = _find_executable("agent-reach", "CYRA_AGENT_REACH_EXE")
    if not executable:
        return {
            "ok": False,
            "operation": "status",
            "error": "AgentReach no está instalado o CYRA no encuentra su ejecutable.",
        }
    try:
        completed = _run([executable, "doctor", "--json"], timeout=60)
    except subprocess.TimeoutExpired:
        return {"ok": False, "operation": "status", "error": "El diagnóstico de AgentReach excedió 60 segundos."}
    if completed.returncode:
        return _failure(completed, "status")
    try:
        channels = json.loads(completed.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "operation": "status", "error": "AgentReach devolvió un diagnóstico no válido."}
    available = [name for name, data in channels.items() if data.get("status") == "ok"]
    return {
        "ok": True,
        "operation": "status",
        "available_count": len(available),
        "total_count": len(channels),
        "available": available,
        "channels": channels,
    }


def _run_agent_reach_python(script: str, value: str, operation: str, *, timeout: int = _DEFAULT_TIMEOUT) -> dict[str, Any]:
    python = _python()
    if not python:
        return {"ok": False, "operation": operation, "error": "No se encontró el entorno Python de AgentReach/Hermes."}
    try:
        completed = _run([python, "-c", script, value], timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "operation": operation, "error": f"AgentReach excedió el límite de {timeout} segundos."}
    if completed.returncode:
        return _failure(completed, operation)
    return {"ok": True, "operation": operation, "content": completed.stdout[:_MAX_OUTPUT_CHARS].strip()}


def _read_url(url: str) -> dict[str, Any]:
    if not url:
        return {"ok": False, "operation": "read_url", "error": "Falta la URL pública que se debe leer."}
    script = (
        "import sys; "
        "from agent_reach.channels.web import WebChannel; "
        "print(WebChannel().read(sys.argv[1]))"
    )
    result = _run_agent_reach_python(script, url, "read_url")
    if result.get("ok"):
        content = str(result.get("content") or "")
        links = _save_read_context(url, content)
        result["url"] = url
        result["links"] = links[:80]
        result["guidance"] = (
            "Para ampliar uno de estos titulares usa operation=follow_up y una query breve; "
            "no vuelvas a leer la portada ni ejecutes status."
        )
    return result


def _follow_up(query: str) -> dict[str, Any]:
    if not query.strip():
        return {"ok": False, "operation": "follow_up", "error": "Falta indicar qué noticia o enlace se debe ampliar."}
    context = _load_read_context()
    current_query = str(context.get("query", "") or "").strip()
    links = list(context.get("links") or [])
    if not links:
        return {
            "ok": False,
            "operation": "follow_up",
            "error": "No hay una página anterior en el contexto de AgentReach. Primero use read_url.",
        }
    # Si la query actual no guarda relación con el contexto guardado,
    # no ampliamos un tema viejo por匹配 débil.
    terms = {
        term for term in re.findall(r"[a-záéíóúüñ0-9]{2,}", query.casefold())
        if term not in _QUERY_STOPWORDS
    }
    context_terms = {
        term for term in re.findall(r"[a-záéíóúüñ0-9]{2,}", current_query.casefold())
        if term not in _QUERY_STOPWORDS
    }
    shared = terms & context_terms
    if not terms or not context_terms:
        pass
    elif len(shared) == 0:
        return {
            "ok": False,
            "operation": "follow_up",
            "error": "La consulta no coincide con el tema de la página anterior; no se ampliará contenido antiguo.",
            "available_links": links[:30],
        }
    elif (
        len(shared) < min(2, len(terms), len(context_terms))
        and len(shared) / max(1, min(len(terms), len(context_terms))) < 0.5
    ):
        return {
            "ok": False,
            "operation": "follow_up",
            "error": "La consulta no coincide con el tema de la página anterior; no se ampliará contenido antiguo.",
            "available_links": links[:30],
        }
    ranked: list[tuple[int, dict[str, str]]] = []
    for link in links:
        haystack = f"{link.get('title', '')} {link.get('url', '')}".casefold()
        score = sum(3 if term in str(link.get("title", "")).casefold() else 1 for term in terms if term in haystack)
        if score:
            ranked.append((score, link))
    ranked.sort(key=lambda item: item[0], reverse=True)
    if not ranked:
        return {
            "ok": False,
            "operation": "follow_up",
            "error": "No encontré un enlace coincidente en la página anterior.",
            "available_links": links[:30],
        }
    selected = ranked[0][1]
    result = _read_url(str(selected["url"]))
    result["operation"] = "follow_up"
    result["matched_title"] = selected.get("title", "")
    result["matched_url"] = selected.get("url", "")
    return result


def _read_rss(url: str, limit: int) -> dict[str, Any]:
    if not url:
        return {"ok": False, "operation": "read_rss", "error": "Falta la URL del RSS o Atom."}
    safe_limit = max(1, min(int(limit or 10), 25))
    script = """
import json, sys
from agent_reach.utils.url import normalize_public_http_url
import feedparser
url = normalize_public_http_url(sys.argv[1])
feed = feedparser.parse(url)
if getattr(feed, 'bozo', False) and not feed.entries:
    raise RuntimeError(str(getattr(feed, 'bozo_exception', 'RSS inválido')))
items = []
for entry in feed.entries[:%d]:
    items.append({
        'title': str(entry.get('title', '')),
        'link': str(entry.get('link', '')),
        'published': str(entry.get('published', entry.get('updated', ''))),
        'summary': str(entry.get('summary', ''))[:1200],
    })
print(json.dumps({'feed': str(feed.feed.get('title', '')), 'url': url, 'items': items}, ensure_ascii=False))
""" % safe_limit
    result = _run_agent_reach_python(script, url, "read_rss")
    if result.get("ok"):
        try:
            result["content"] = json.loads(str(result["content"]))
        except json.JSONDecodeError:
            result["ok"] = False
            result["error"] = "AgentReach no pudo interpretar el RSS."
    return result


def _youtube_transcript(url: str, language: str) -> dict[str, Any]:
    if not url:
        return {"ok": False, "operation": "youtube_transcript", "error": "Falta la URL de YouTube."}
    python = _python()
    if not python:
        return {"ok": False, "operation": "youtube_transcript", "error": "No se encontró el entorno de AgentReach/Hermes."}
    languages = str(language or "es,en").replace(" ", "")[:40]
    # Use the yt-dlp module from AgentReach's environment so this also works
    # when its executable directory is absent from CYRA's PATH.
    with tempfile.TemporaryDirectory(prefix="cyra-agent-reach-") as temp_dir:
        output_template = str(Path(temp_dir) / "%(id)s.%(ext)s")
        command = [
            python, "-m", "yt_dlp", "--skip-download", "--write-subs",
            "--write-auto-subs", "--sub-format", "vtt", "--sub-langs",
            languages, "--no-playlist", "-o", output_template, url,
        ]
        try:
            completed = _run(command, timeout=120)
        except subprocess.TimeoutExpired:
            return {"ok": False, "operation": "youtube_transcript", "error": "La extracción de subtítulos excedió 120 segundos."}
        subtitle_files = sorted(Path(temp_dir).glob("*.vtt"))
        if completed.returncode or not subtitle_files:
            if completed.returncode:
                return _failure(completed, "youtube_transcript")
            return {
                "ok": False,
                "operation": "youtube_transcript",
                "error": "El video no ofrece subtítulos para los idiomas solicitados.",
            }
        text = subtitle_files[0].read_text(encoding="utf-8", errors="replace")
        return {
            "ok": True,
            "operation": "youtube_transcript",
            "language": languages,
            "content": text[:_MAX_OUTPUT_CHARS],
        }


def agent_reach(parameters: dict | None = None, player=None) -> dict[str, Any]:
    """Execute one of CYRA's allow-listed AgentReach read operations."""
    parameters = dict(parameters or {})
    operation = str(parameters.get("operation", "status")).strip().lower()
    try:
        if operation == "status":
            return _doctor()
        if operation == "read_url":
            return _read_url(str(parameters.get("url", "")).strip())
        if operation == "follow_up":
            return _follow_up(str(parameters.get("query", "")).strip())
        if operation == "read_rss":
            return _read_rss(str(parameters.get("url", "")).strip(), int(parameters.get("limit", 10)))
        if operation == "youtube_transcript":
            return _youtube_transcript(
                str(parameters.get("url", "")).strip(),
                str(parameters.get("language", "es.*,en.*")),
            )
    except (OSError, ValueError) as exc:
        return {"ok": False, "operation": operation, "error": str(exc)}
    return {
        "ok": False,
        "operation": operation,
        "error": "Operación no permitida. Use status, read_url, follow_up, read_rss o youtube_transcript.",
    }
