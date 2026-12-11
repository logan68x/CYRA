"""Real image/screen analysis routed independently from CYRA's voice model."""
from __future__ import annotations

import base64
import io
import json
import mimetypes
import threading
import urllib.request
import urllib.error
from pathlib import Path

from PIL import Image

try:
    from mss import mss
except ImportError:
    mss = None

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_all_config() -> dict:
    cfg = {}
    for path in (
        BASE_DIR / "config" / "cyra_config.json",
        BASE_DIR / "config" / "api_keys.json",
        BASE_DIR / "config" / "capability_routing.json",
    ):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if path.name == "capability_routing.json":
                cfg["capabilities"] = data
            else:
                cfg.update(data)
        except Exception:
            pass
    return cfg


def _capture_screen(monitor_index: int = 1) -> tuple[bytes, str]:
    if mss is not None:
        with mss() as sct:
            index = monitor_index if 0 <= monitor_index < len(sct.monitors) else 1
            screenshot = sct.grab(sct.monitors[index])
            image = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")
    else:
        from PIL import ImageGrab
        image = ImageGrab.grab(all_screens=monitor_index == 0).convert("RGB")
    image.thumbnail((1600, 1000), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=82)
    return buffer.getvalue(), "image/jpeg"


def _load_image(path_value: str) -> tuple[bytes, str]:
    path = Path(path_value).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"No se encontró la imagen: {path}")
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return path.read_bytes(), mime


def _ollama_models(url: str) -> list[str]:
    with urllib.request.urlopen(url.rstrip("/") + "/api/tags", timeout=3) as response:
        data = json.loads(response.read().decode("utf-8"))
    return [str(item.get("name") or item.get("model")) for item in data.get("models", []) if item.get("name") or item.get("model")]


VISION_MARKERS = (
    "vision", "-vl", "/vl", "llava", "minicpm", "moondream", "granite3.2",
    "gemma3", "gemma-3", "omni",
)


def _is_vision_model(name: str) -> bool:
    return any(marker in name.lower() for marker in VISION_MARKERS)


def _ollama_model_capabilities(url: str, name: str) -> list[str]:
    """Capacidades reales del modelo según Ollama /api/show ([] si falla)."""
    try:
        req = urllib.request.Request(
            url.rstrip("/") + "/api/show",
            data=json.dumps({"model": name, "verbose": False}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as response:
            data = json.loads(response.read().decode("utf-8"))
        return [str(c) for c in (data.get("capabilities") or [])]
    except Exception:
        return []


def _select_vision_model(models: list[str], preferred: str = "",
                         url: str = "http://localhost:11434") -> str:
    if preferred and preferred in models:
        return preferred
    # 1) Verdad de capacidades: /api/show declara 'vision'. Robusto ante GGUF
    #    renombrados (p. ej. gemma-4-e4b sin visión real).
    detailed = []
    for name in models:
        caps = _ollama_model_capabilities(url, name)
        if "vision" in caps:
            detailed.append(name)
    if detailed:
        # Preferir modelos multimodales capaces con texto/OCR multilingüe;
        # moondream queda como opción liviana pero de segundo orden (débil en
        # español), y los multipropósito grandes al final (VRAM).
        def _rank(n: str) -> int:
            low = n.lower()
            if ("-vl" in low or "/vl" in low or "vl:" in low or "2.5vl" in low
                    or "2vl" in low or "granite" in low or "llava" in low or "minicpm" in low):
                return 0
            if "vision" in low:
                return 1
            if "moondream" in low:
                return 2
            return 3  # grandes/multipropósito que declararon vision: último recurso
        detailed.sort(key=_rank)
        return detailed[0]
    # 2) Fallback heurístico por nombre.
    return next((name for name in models if _is_vision_model(name)), "")


def _vision_candidates(models: list[str], preferred: str = "",
                       url: str = "http://localhost:11434") -> list[str]:
    """Lista ORDENADA de modelos de visión para intentar en cadena."""
    ordered: list[str] = []
    if preferred and preferred in models:
        ordered.append(preferred)
    detailed = [m for m in models if "vision" in _ollama_model_capabilities(url, m)]
    if not detailed:
        detailed = [m for m in models if _is_vision_model(m)]

    def _rank(n: str) -> int:
        low = n.lower()
        if ("-vl" in low or "/vl" in low or "vl:" in low or "2.5vl" in low
                or "2vl" in low or "granite" in low or "llava" in low or "minicpm" in low):
            return 0
        if "vision" in low:
            return 1
        if "moondream" in low:
            return 2
        return 3

    for m in sorted(detailed, key=_rank):
        if m not in ordered:
            ordered.append(m)
    return ordered


def vision_models_report(cfg: "dict | None" = None) -> "dict | None":
    """Inventario de modelos de visión LOCALES disponibles en Ollama.

    Devuelve None si Ollama no responde. Uso: CYRA puede saber con qué
    modelos de visión cuenta antes de analizar una imagen.
    """
    cfg = cfg or _load_all_config()
    ollama_url = str(
        (cfg.get("capabilities", {}).get("vision", {}) or {}).get("ollama_url")
        or cfg.get("ollama_url") or "http://localhost:11434"
    )
    try:
        installed = _ollama_models(ollama_url)
    except Exception:
        return None
    # Verdad de capacidades por /api/show; si la API vieja no las informa,
    # se usa la heurística de nombre como respaldo.
    visual = [m for m in installed if "vision" in _ollama_model_capabilities(ollama_url, m)]
    if not visual:
        visual = [m for m in installed if _is_vision_model(m)]
    return {
        "ok": True,
        "ollama_url": ollama_url,
        "vision_models": visual,
        "vision_count": len(visual),
        "all_models": installed,
        "auto_prepare": "moondream",
    }


_pulling_lock = threading.Lock()
_pulling_model = ""


def _auto_prepare_vision_model(model: str = "qwen2.5vl:3b") -> bool:
    """Descarga en segundo plano un modelo visual gratuito si falta (OCR
    multilingüe decente). Devuelve True si se disparó la descarga."""
    global _pulling_model
    with _pulling_lock:
        try:
            installed = _ollama_models("http://localhost:11434")
            has_vision = any(
                "vision" in _ollama_model_capabilities("http://localhost:11434", m)
                for m in installed
            ) or any(_is_vision_model(m) for m in installed)
            if has_vision:
                return False  # ya hay modelo visual; no hace falta preparar
        except Exception:
            return False
        if _pulling_model:
            return True  # ya hay una descarga en curso
        import subprocess

        def _do_pull() -> None:
            global _pulling_model
            try:
                subprocess.run(
                    ["ollama", "pull", model], capture_output=True, timeout=1800,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            finally:
                _pulling_model = ""

        _pulling_model = model
        threading.Thread(target=_do_pull, name="cyra-vision-prepare", daemon=True).start()
        return True


def _call_ollama(image: bytes, prompt: str, url: str, model: str) -> str:
    payload = {
        "model": model,
        "stream": False,
        "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(image).decode("ascii")]}],
        "options": {"temperature": 0.2},
    }
    request = urllib.request.Request(
        url.rstrip("/") + "/api/chat", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Ollama respondió {exc.code}: {detail}") from exc
    return str(data.get("message", {}).get("content") or "").strip()


def _call_ollama_text(prompt: str, url: str, model: str) -> str:
    payload = {"model": model, "stream": False, "messages": [{"role": "user", "content": prompt}]}
    request = urllib.request.Request(
        url.rstrip("/") + "/api/chat", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        data = json.loads(response.read().decode("utf-8"))
    return str(data.get("message", {}).get("content") or "").strip()


_MODEL_ERROR_MARKERS = (
    "does not support image",
    "does not support images",
    "doesn't support image",
    "cannot read",
    "image input",
    "not support image",
    "image_url",  # el modelo devolvió el payload crudo en vez de analizarlo
)


def _looks_like_model_error(text: str) -> bool:
    """Detecta respuestas que en realidad son errores del modelo/proveedor
    (p. ej. 'Cannot read "image.png" (this model does not support image input)')
    devueltas con status 200 como si fueran contenido válido."""
    lowered = text.lower()
    return any(marker in lowered for marker in _MODEL_ERROR_MARKERS)


def _looks_english(text: str) -> bool:
    lowered = f" {text.lower()} "
    markers = (" the ", " this ", " image ", " is ", " and ", " with ", " depicts ")
    return sum(marker in lowered for marker in markers) >= 3


def _looks_degenerate(text: str) -> bool:
    """Detecta respuestas degeneradas: bucle del mismo token/frase
    (típico de modelos visuales pequeños frente a prompts que no manejan)."""
    t = text.strip()
    if len(t) < 40:
        return False
    words = t.split()
    if len(words) >= 8 and len(set(words)) <= 2:
        return True
    # misma sílaba/palabra repetida > 60%
    if words and words.count(words[0]) / len(words) > 0.6:
        return True
    return False


def _call_gemini(image: bytes, mime: str, prompt: str, key: str, model: str) -> str:
    dep_map = {
        "gemini-2.5-flash": "gemini-3.8-flash",
        "gemini-2.5-pro": "gemini-3.8-flash",
        "gemini-2.0-flash": "gemini-3.8-flash",
        "gemini-1.5-flash": "gemini-3.8-flash",
    }
    model = model if model.startswith("gemini-") else "gemini-3.8-flash"
    model = dep_map.get(model, model)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    payload = {"contents": [{"parts": [
        {"text": prompt},
        {"inline_data": {"mime_type": mime, "data": base64.b64encode(image).decode("ascii")}},
    ]}]}
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=90) as response:
        data = json.loads(response.read().decode("utf-8"))
    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    return "\n".join(str(part.get("text") or "") for part in parts).strip()


def _call_openai_vision(image: bytes, mime: str, prompt: str, url: str, model: str, key: str = "") -> str:
    base = url.rstrip("/")
    if not model:
        models_url = base + ("/models" if base.endswith("/v1") else "/v1/models")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        with urllib.request.urlopen(urllib.request.Request(models_url, headers=headers), timeout=5) as response:
            models = json.loads(response.read().decode("utf-8")).get("data", [])
        def _is_free_visual(item):
            name = str(item.get("id") or "").lower()
            visual = any(marker in name for marker in ("vision", "-vl", "/vl", "omni"))
            free = any(marker in name for marker in (":free", "/free", "free/", "free-", "-free"))
            return visual and free
        vision_model = next((item for item in models if _is_free_visual(item)), None)
        if not vision_model:
            raise RuntimeError("OmniRoute no informó un modelo visual gratuito verificable.")
        model = str(vision_model.get("id"))
    endpoint = base + ("/chat/completions" if base.endswith("/v1") else "/v1/chat/completions")
    data_url = f"data:{mime};base64,{base64.b64encode(image).decode('ascii')}"
    payload = {"model": model, "messages": [{"role": "user", "content": [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": data_url}},
    ]}], "temperature": 0.2}
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers)
    with urllib.request.urlopen(request, timeout=120) as response:
        data = json.loads(response.read().decode("utf-8"))
    return str(data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()


def screen_vision(parameters: dict, player=None) -> str:
    action = str(parameters.get("action") or "describe").lower()
    question = str(parameters.get("question") or "").strip()
    prompts = {
        "describe": "Describe detalladamente esta imagen o pantalla en español.",
        "read": "Transcribe y organiza todo el texto legible. No inventes texto oculto.",
        "help": f"Analiza la imagen y brinda ayuda práctica para esta tarea: {question}",
        "question": question or "Responde qué muestra esta imagen.",
        "analyze": question or "Analiza objetos, texto, contexto y posibles conclusiones, separando hechos de inferencias.",
    }
    prompt = "Responde exclusivamente en español. " + prompts.get(action, question or prompts["describe"])
    try:
        image, mime = _load_image(str(parameters.get("image_path"))) if parameters.get("image_path") else _capture_screen(int(parameters.get("monitor", 1)))
    except Exception as exc:
        return f"Error al obtener la imagen: {exc}"

    cfg = _load_all_config()
    vision = cfg.get("capabilities", {}).get("vision", {})
    provider = str(parameters.get("provider") or vision.get("provider") or "auto").lower()
    preferred = str(parameters.get("model") or vision.get("model") or "").strip()
    errors = []

    if provider in {"auto", "ollama"}:
        ollama_url = str(vision.get("ollama_url") or cfg.get("ollama_url") or "http://localhost:11434")
        try:
            models = _ollama_models(ollama_url)
            candidates = _vision_candidates(models, preferred, url=ollama_url)
            analyzed = False
            for model in candidates:
                try:
                    # moondream y llava rinden mejor en inglés; luego se traduce.
                    eff_prompt = prompt
                    if any(tag in model.lower() for tag in ("moondream", "llava")):
                        eff_prompt = (
                            "Answer briefly and factually in English. "
                            + prompt.replace("Responde exclusivamente en español. ", "")
                        )
                    answer = _call_ollama(image, eff_prompt, ollama_url, model)
                except Exception as exc:
                    errors.append(f"Ollama '{model}': {exc}")
                    continue  # probar el siguiente modelo de la cadena
                if answer and _looks_degenerate(answer):
                    errors.append(f"Ollama: '{model}' generó una respuesta degenerada; probando otro modelo.")
                    continue
                if answer and not _looks_like_model_error(answer):
                    if _looks_english(answer):
                        translated = _call_ollama_text(
                            "Traduce al español el siguiente análisis sin agregar información nueva:\n\n" + answer,
                            ollama_url, model,
                        )
                        if translated:
                            answer = translated
                    return answer
                if answer:
                    errors.append(f"Ollama: el modelo '{model}' respondió un error de formato en vez de analizar la imagen.")
                else:
                    errors.append(f"Ollama: '{model}' respondió vacío.")
                analyzed = True
            if not candidates:
                # Sin modelo visual local: preparar uno gratuito y avisar al usuario.
                available = [m for m in models]
                if _auto_prepare_vision_model("qwen2.5vl:3b"):
                    return (
                        "Un momento, señor: estoy preparando mi modelo de visión "
                        "(descargando 'qwen2.5vl' gratuito en Ollama). "
                        "Dame unos segundos y repetí la orden."
                    )
                errors.append(
                    "Ollama está activo pero no tiene modelo visual compatible. "
                    f"Instalados: {', '.join(available) or 'ninguno'}. "
                    "Recomendado: ollama pull qwen2.5vl:3b (o llama3.2-vision)."
                )
        except Exception as exc:
            errors.append(f"Ollama Vision: {exc}")

    if provider in {"auto", "omniroute"}:
        omni = cfg.get("capabilities", {}).get("model_router", {}).get("omniroute", {})
        try:
            from core.omniroute_auth import get_omniroute_token
            answer = _call_openai_vision(
                image, mime, prompt,
                str(omni.get("url") or vision.get("omniroute_url") or "http://localhost:20128"),
                preferred, str(omni.get("api_key") or get_omniroute_token() or ""),
            )
            if answer and not _looks_like_model_error(answer):
                return answer
            if answer:
                errors.append("OmniRoute Vision: el modelo seleccionado no soporta imágenes; probá uno multimodal (con 'vision', '-vl' u 'omni' en el nombre).")
        except Exception as exc:
            errors.append(f"OmniRoute Vision: {exc}")

    if provider in {"auto", "gemini"} and str(cfg.get("gemini_api_key") or "").strip():
        try:
            answer = _call_gemini(image, mime, prompt, str(cfg["gemini_api_key"]).strip(), preferred)
            if answer and not _looks_like_model_error(answer):
                return answer
            if answer:
                errors.append(f"Gemini: el modelo '{preferred or 'gemini-2.5-flash'}' no soporta imágenes en este proveedor.")
        except Exception as exc:
            errors.append(f"Gemini Vision: {exc}")

    if provider not in {"auto", "ollama", "omniroute", "gemini"}:
        # Proveedor personalizado del catálogo (p. ej. 9rouuter / 9route / etc.):
        # se resuelve su URL y clave desde la configuración de providers custom
        # y el nombre real del modelo desde el catálogo local.
        try:
            custom = next(
                (p for p in (cfg.get("custom_model_providers") or []) if str(p.get("id") or "").lower() == provider),
                None,
            )
            if custom:
                base = str(custom.get("base_url") or "").rstrip("/")
                key = str(custom.get("api_key") or "")
                if not key:
                    # El servidor puede compartir el auth del router local (OmniRoute)
                    # aunque esté registrado como proveedor custom (p. ej. 9ROUUTER).
                    try:
                        from core.omniroute_auth import get_omniroute_token
                        key = get_omniroute_token() or ""
                    except Exception:
                        pass
                model_name = preferred
                if model_name:
                    try:
                        from core.model_catalog import get_model
                        info = get_model(model_name)
                        if info:
                            model_name = str(info.get("model_name") or model_name)
                    except Exception:
                        pass
                else:
                    try:
                        from core.model_catalog import list_models
                        candidates = [m for m in list_models() if m["provider"] == provider]
                        visual = next((m for m in candidates if "vision" in str(m.get("model_name") or "").lower() or "-vl" in str(m.get("model_name") or "").lower()), None)
                        model_name = str((visual or (candidates[0] if candidates else None) or {}).get("model_name") or "")
                    except Exception:
                        pass
                if model_name:
                    answer = _call_openai_vision(image, mime, prompt, base, model_name, key)
                    if answer and not _looks_like_model_error(answer):
                        return answer
                    if answer:
                        errors.append(f"{provider} Vision: el modelo '{model_name}' no soporta imágenes; elegí uno multimodal (con 'vision', '-vl' u 'omni' en el nombre).")
                    else:
                        errors.append(f"{provider} Vision: respuesta vacía")
                else:
                    errors.append(f"{provider} Vision: no se encontró un modelo para este proveedor.")
            else:
                errors.append(f"{provider} Vision: proveedor no encontrado en la configuración.")
        except Exception as exc:
            errors.append(f"{provider} Vision: {exc}")

    return "No se pudo analizar la imagen. " + " | ".join(errors or ["Configura un modelo visual o una API key compatible."])
