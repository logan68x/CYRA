"""code_helper.py — Genera, edita, explica y guarda código.

Cuando el usuario pide código:
  - action="explain"  -> devuelve explicación (solo texto en el chat)
  - action="write"/"build"/"auto" -> genera el código, lo devuelve para el chat
    y lo guarda en Descargas/Archivos CYRA/<lenguaje>/archivo.ext
"""
import os
import re
import json
import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
API_FILE = BASE_DIR / "config" / "api_keys.json"

# Extensiones por lenguaje
_EXT = {
    "python": "py", "javascript": "js", "typescript": "ts", "java": "java",
    "c": "c", "cpp": "cpp", "c++": "cpp", "csharp": "cs", "c#": "cs",
    "go": "go", "rust": "rs", "ruby": "rb", "php": "php", "swift": "swift",
    "kotlin": "kt", "html": "html", "css": "css", "sql": "sql", "bash": "sh",
    "shell": "sh", "json": "json", "r": "r", "lua": "lua", "dart": "dart",
}


def _get_api_key() -> str:
    try:
        return json.loads(API_FILE.read_text(encoding="utf-8")).get("gemini_api_key", "")
    except Exception:
        return ""


def _downloads_dir() -> Path:
    """Carpeta de Descargas del usuario (Windows / fallback ~/Downloads)."""
    home = Path(os.path.expanduser("~"))
    candidates = [home / "Downloads", home / "Descargas"]
    for c in candidates:
        if c.exists():
            return c
    return home / "Downloads"


def _CYRA_folder(language: str) -> Path:
    """Descargas/Archivos CYRA/<lenguaje>/  (la crea si no existe)."""
    lang = (language or "otros").lower().strip()
    folder = _downloads_dir() / "Archivos CYRA" / lang
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _slug(text: str) -> str:
    text = (text or "codigo").lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return (text[:40] or "codigo")


def _extract_code(raw: str) -> tuple[str, str]:
    """Extrae el bloque de código de una respuesta markdown. Devuelve (code, lang)."""
    m = re.search(r"```(\w+)?\s*\n(.*?)```", raw, re.DOTALL)
    if m:
        return m.group(2).strip(), (m.group(1) or "").lower()
    return raw.strip(), ""


def _generate_openrouter(description: str, language: str) -> str:
    """Respaldo: genera código vía OpenRouter cuando Gemini falla."""
    try:
        from actions.openrouter_agent import openrouter_agent
        query = (
            f"Genera código en {language} que haga lo siguiente: {description}. "
            f"Devuelve SOLO el código dentro de un bloque markdown ```{language}```. "
            "Sin explicaciones extra."
        )
        return openrouter_agent(query=query)
    except Exception as e:
        return f"__ERROR__{e}"


def _generate(description: str, language: str) -> str:
    """Llama a Gemini para generar código limpio."""
    from google import genai
    client = genai.Client(api_key=_get_api_key())
    prompt = (
        f"Genera código en {language} que haga lo siguiente: {description}.\n"
        "Devuelve SOLO el código dentro de un bloque markdown ```"
        f"{language}```. Sin explicaciones extra, código limpio y funcional."
    )
    resp = client.models.generate_content(
        model="gemini-3.8-flash",
        contents=[prompt],
    )
    return (resp.text or "").strip()


def code_helper(parameters: dict, player=None, speak=None) -> str:
    action = (parameters.get("action") or "auto").lower()
    description = parameters.get("description", "")
    language = (parameters.get("language") or "python").lower()
    output_path = parameters.get("output_path", "")
    file_path = parameters.get("file_path", "")
    code = parameters.get("code", "")

    # --- Explicar código existente o provisto ---
    if action == "explain":
        target = code
        if not target and file_path:
            try:
                target = Path(file_path).read_text(encoding="utf-8")
            except Exception as e:
                return f"No pude leer el archivo: {e}"
        if not target:
            return "No hay código para explicar."
        try:
            from google import genai
            client = genai.Client(api_key=_get_api_key())
            resp = client.models.generate_content(
                model="gemini-3.8-flash",
                contents=[f"Explica de forma clara y breve, en español, qué hace este código:\n\n{target}"],
            )
            return (resp.text or "").strip()
        except Exception as e:
            return f"Error al explicar el código: {e}"

    # --- Solo mostrar código en el chat, SIN guardar ---
    if action in ("show", "display", "muestra", "mostrar"):
        if not description and not code:
            return "Necesito una descripción de qué código mostrar."
        if code:
            raw_code = code
        else:
            try:
                raw = _generate(description, language)
            except Exception:
                raw = _generate_openrouter(description, language)
            if raw.startswith("__ERROR__"):
                return f"Error generando el código: {raw[9:]}"
            raw_code, detected_lang = _extract_code(raw)
            if detected_lang and detected_lang in _EXT:
                language = detected_lang
        return f"Aquí tiene, jefe:\n\n```{language}\n{raw_code}\n```"

    # --- Generar / escribir / construir código ---
    if not description and not code:
        return "Necesito una descripción de qué código generar."

    if code:
        raw_code, detected_lang = code, ""
    else:
        # Intentar Gemini; si falla (ej. cuota 429), usar OpenRouter
        try:
            raw = _generate(description, language)
        except Exception:
            raw = _generate_openrouter(description, language)
        if raw.startswith("__ERROR__"):
            return f"Error generando el código: {raw[9:]}"
        raw_code, detected_lang = _extract_code(raw)

    if detected_lang and detected_lang in _EXT:
        language = detected_lang

    ext = _EXT.get(language, "txt")

    # Determinar ruta de guardado
    if output_path and Path(output_path).is_absolute():
        save_path = Path(output_path)
        save_path.parent.mkdir(parents=True, exist_ok=True)
    else:
        ts = datetime.datetime.now().strftime("%H%M%S")
        if output_path:
            # Usar solo el nombre del archivo, ignorar carpetas relativas como ./
            base = Path(output_path).name
            fname = base if "." in base else f"{base}.{ext}"
        else:
            fname = f"{_slug(description)}_{ts}.{ext}"
        save_path = _CYRA_folder(language) / fname

    try:
        save_path.write_text(raw_code, encoding="utf-8")
    except Exception as e:
        # Si falla el guardado, igual devolvemos el código al chat
        return (
            f"Generé el código pero no pude guardarlo ({e}).\n\n"
            f"```{language}\n{raw_code}\n```"
        )

    # Marcador especial: la UI lo convierte en una tarjeta con botón "Abrir carpeta".
    # Formato: __FILE_SAVED__|<ruta_completa>|<nombre>|<lenguaje>
    return f"__FILE_SAVED__|{save_path}|{save_path.name}|{language}"
