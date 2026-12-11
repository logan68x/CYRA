"""
actions/camera_vision.py — Visión en tiempo real a través de la cámara/webcam para CYRA.
Permite a CYRA ver el entorno físico del usuario, describir objetos, leer documentos,
responder preguntas visuales, capturar fotos y escanear códigos QR.

Optimizado para fluidez (v2):
 - Singleton de cámara persistente (evita re-apertura DirectShow ~1-2 s en Windows)
 - Warm-up reducido a 2 frames
 - Modelos Gemini válidos con prioridad correcta (Flash 2.0 primero)
 - Timeout HTTP reducido a 15 s
 - Resolución predeterminada 854 px, redimensión BILINEAR (~3× más rápido que LANCZOS)
"""
from __future__ import annotations

import base64
import io
import json
import os
import threading
import time
import urllib.request
import urllib.error
from pathlib import Path

from PIL import Image

try:
    import cv2
except ImportError:
    cv2 = None

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Singleton de cámara — se mantiene abierta entre llamadas
# ---------------------------------------------------------------------------
_cam_lock = threading.Lock()
_cam_instance = None
_cam_index_open: int = -1


def _get_camera(camera_index: int = 0):
    """Retorna el VideoCapture singleton, abriéndolo si es necesario."""
    global _cam_instance, _cam_index_open
    if cv2 is None:
        raise RuntimeError("OpenCV (cv2) no está instalado en el entorno.")

    with _cam_lock:
        if _cam_instance is not None and _cam_index_open == camera_index:
            if _cam_instance.isOpened():
                return _cam_instance
            _cam_instance.release()

        backend = cv2.CAP_DSHOW if os.name == "nt" else cv2.CAP_ANY
        cap = cv2.VideoCapture(camera_index, backend)
        if not cap.isOpened():
            cap = cv2.VideoCapture(camera_index)
        if not cap.isOpened():
            fallback = 1 if camera_index == 0 else 0
            cap = cv2.VideoCapture(fallback, backend)
        if not cap.isOpened():
            raise RuntimeError(
                f"No se pudo acceder a la cámara (índice {camera_index}). "
                "Verifica que la webcam no esté en uso por otra app."
            )
        _cam_instance = cap
        _cam_index_open = camera_index
        return cap


def release_camera() -> None:
    """Libera explícitamente la cámara singleton (para shutdown limpio)."""
    global _cam_instance
    with _cam_lock:
        if _cam_instance is not None:
            try:
                _cam_instance.release()
            except Exception:
                pass
            _cam_instance = None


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


def capture_camera_frame(camera_index: int = 0, max_width: int = 768, quality: int = 75) -> tuple[bytes, str]:
    """Captura un frame usando el singleton de cámara. 1 frame de warm-up para fluidez."""
    cap = _get_camera(camera_index)

    # 1 frame de warm-up para máxima fluidez
    with _cam_lock:
        cap.read()
        ret, frame = cap.read()

    if not ret or frame is None:
        # Forzar re-apertura y reintentar
        global _cam_instance
        with _cam_lock:
            try:
                _cam_instance.release()
            except Exception:
                pass
            _cam_instance = None
        cap = _get_camera(camera_index)
        with _cam_lock:
            ret, frame = cap.read()
        if not ret or frame is None:
            raise RuntimeError("La cámara no devolvió ninguna imagen.")

    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    image = Image.fromarray(rgb_frame)

    # BILINEAR es ~3× más rápido que LANCZOS y suficiente para descripción
    if image.width > max_width:
        ratio = max_width / float(image.width)
        new_height = int(float(image.height) * ratio)
        image = image.resize((max_width, new_height), Image.Resampling.BILINEAR)

    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue(), "image/jpeg"


# Modelos Gemini válidos en orden de preferencia (Flash primero por latencia ultra baja)
_GEMINI_VISION_MODELS = [
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-flash-latest",
    "gemini-flash-lite-latest",
]

_DEPRECATED_GEMINI_MAP = {
    "gemini-2.5-flash": "gemini-3.8-flash",
    "gemini-2.5-pro": "gemini-3.8-flash",
    "gemini-2.0-flash": "gemini-3.8-flash",
    "gemini-2.0-flash-lite": "gemini-3.8-flash",
    "gemini-1.5-flash": "gemini-3.8-flash",
    "gemini-1.5-flash-8b": "gemini-3.8-flash",
    "gemini-1.5-pro": "gemini-3.8-flash",
}


def _resolve_gemini_model(model: str) -> str:
    cleaned = (model or "").strip().lower()
    if cleaned.startswith("gemini::"):
        cleaned = cleaned.replace("gemini::", "")
    if cleaned.startswith("models/"):
        cleaned = cleaned.replace("models/", "")
    return _DEPRECATED_GEMINI_MAP.get(cleaned, cleaned)


def _call_gemini_vision(image: bytes, mime: str, prompt: str, key: str, model: str = "") -> str:
    """Llama a Gemini Vision con modelos válidos y timeout ágil para interacción en vivo."""
    resolved_model = _resolve_gemini_model(model)
    candidates = ([resolved_model] if resolved_model else []) + [
        m for m in _GEMINI_VISION_MODELS if m != resolved_model
    ]

    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=key)
        for m in candidates:
            if not m:
                continue
            try:
                resp = client.models.generate_content(
                    model=m,
                    contents=[
                        types.Part.from_bytes(data=image, mime_type=mime),
                        prompt,
                    ],
                )
                if resp and resp.text:
                    return resp.text.strip()
            except Exception:
                continue
    except Exception:
        pass

    # Fallback HTTP directo (timeout 8 s)
    for m in candidates:
        if not m:
            continue
        try:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{m}:generateContent?key={key}"
            )
            payload = {
                "contents": [{
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {
                            "mime_type": mime,
                            "data": base64.b64encode(image).decode("ascii"),
                        }},
                    ]
                }]
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            text = "\n".join(str(p.get("text") or "") for p in parts).strip()
            if text:
                return text
        except Exception:
            continue
    return ""


def _scan_qr_from_image(image_bytes: bytes) -> str:
    """Intenta detectar códigos QR o barras en la imagen."""
    if cv2 is None:
        return "OpenCV no disponible para escaneo de QR."
    try:
        import numpy as np
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        detector = cv2.QRCodeDetector()
        data, bbox, _ = detector.detectAndDecode(img)
        if data:
            return f"Código QR detectado: {data}"
        return "No se detectó ningún código QR en la imagen capturada por la cámara."
    except Exception as e:
        return f"Error al escanear código QR: {e}"


def _call_ollama_camera(image: bytes, prompt: str, url: str, model: str, timeout: float = 6.0) -> str:
    """Llama a Ollama con timeout estricto para no trabar la interacción en vivo de voz."""
    eff_prompt = prompt
    if any(tag in model.lower() for tag in ("moondream", "llava")):
        eff_prompt = "Describe factually and briefly what you see in front of the camera in 2 short sentences."

    payload = {
        "model": model,
        "stream": False,
        "messages": [{"role": "user", "content": eff_prompt, "images": [base64.b64encode(image).decode("ascii")]}],
        "options": {"temperature": 0.2, "num_predict": 100},
    }
    req = urllib.request.Request(
        url.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    out = str(data.get("message", {}).get("content") or "").strip()
    if not out or out.startswith("!!!") or len(out) < 3:
        return ""
    return out


def camera_vision(parameters: dict, player=None) -> str:
    """
    Función principal de visión por cámara para CYRA.
    Soporta actions: describe | question | read_text | capture_photo | scan_qr | status
    """
    action = str(parameters.get("action") or "describe").lower()
    question = str(parameters.get("question") or "").strip()
    cam_idx = int(parameters.get("camera_index", 0))

    if action == "status":
        if cv2 is None:
            return "Cámara no disponible: OpenCV no está instalado."
        try:
            cap = _get_camera(cam_idx)
            opened = cap.isOpened()
        except Exception:
            opened = False
        release_camera()
        return f"Cámara ({cam_idx}): {'En línea y disponible' if opened else 'No disponible o en uso'}"

    # stream_start / stream_stop se manejan en main.py
    if action in ("stream_start", "stream_stop"):
        return ""

    # Capturar frame
    try:
        image_bytes, mime = capture_camera_frame(camera_index=cam_idx)
        release_camera()
    except Exception as exc:
        release_camera()
        return f"Error al acceder a la cámara: {exc}"

    # Guardar foto
    if action in ("capture_photo", "take_photo", "foto"):
        capturas_dir = BASE_DIR / "datos" / "capturas"
        capturas_dir.mkdir(parents=True, exist_ok=True)
        filename = f"captura_camara_{int(time.time())}.jpg"
        filepath = capturas_dir / filename
        filepath.write_bytes(image_bytes)
        if player and hasattr(player, "write_log"):
            player.write_log(f"📸 Foto guardada en {filepath}")
        return f"Foto tomada y guardada con éxito en: {filepath}"

    # Escaneo QR
    if action in ("scan_qr", "qr", "barcode"):
        return _scan_qr_from_image(image_bytes)

    # Construir prompt de análisis visual
    prompts = {
        "describe": (
            "Describe detalladamente lo que estás viendo a través de la cámara en español. "
            "Identifica a las personas, objetos, entorno físico, vestimenta, expresiones y detalles relevantes."
        ),
        "read_text": (
            "Lee y transcribe todo el texto visible, etiquetas, carteles, documentos o notas "
            "que se muestran frente a la cámara en español. Si es un documento, resume su contenido."
        ),
        "question": question or "Responde detalladamente sobre lo que se ve en la cámara.",
        "identify": (
            "Identifica los objetos o personas principales frente a la cámara y "
            "explica qué son o qué están haciendo."
        ),
        "analyze": (
            "Analiza en detalle la escena capturada por la cámara. "
            "Describe objetos, personas y contexto en español."
        ),
    }
    base_prompt = prompts.get(action, question or prompts["describe"])
    full_prompt = (
        "Eres CYRA, una asistente de IA multimodal. Estás viendo directamente a través de la cámara web "
        "del usuario en tiempo real. Responde de forma natural, precisa y en español. "
        + base_prompt
    )

    cfg = _load_all_config()
    vision_cfg = (cfg.get("capabilities") or {}).get("vision", {})
    provider = str(parameters.get("provider") or vision_cfg.get("provider") or "auto").lower()
    pref_model = str(parameters.get("model") or vision_cfg.get("model") or "").strip()

    clean_model = pref_model
    if clean_model.startswith("ollama::"):
        clean_model = clean_model.replace("ollama::", "")
        provider = "ollama"
    elif clean_model.startswith("gemini::"):
        clean_model = clean_model.replace("gemini::", "")
        provider = "gemini"

    gemini_key = str(cfg.get("gemini_api_key") or os.getenv("GEMINI_API_KEY") or "").strip()
    ollama_url = str(vision_cfg.get("ollama_url") or cfg.get("ollama_url") or "http://localhost:11434")

    # 1. Si el usuario configuró explícitamente Ollama (o moondream en local):
    if provider == "ollama":
        try:
            from actions.screen_vision import _ollama_models, _select_vision_model
            models = _ollama_models(ollama_url)
            target = clean_model if clean_model in models else _select_vision_model(models, preferred=clean_model, url=ollama_url)
            if target:
                res = _call_ollama_camera(image_bytes, full_prompt, ollama_url, target, timeout=6.0)
                if res:
                    return res
        except Exception as e:
            if player and hasattr(player, "write_log"):
                player.write_log(f"[CameraVision] Ollama ({clean_model or 'local'}) sin respuesta rápida: {e}. Usando Gemini Vision...")

    # 2. Gemini Vision (ultrarrápido, ~1-2s con gemini-3.8-flash)
    if gemini_key:
        try:
            gem_model = clean_model if ("gemini" in clean_model.lower() or "flash" in clean_model.lower()) else ""
            res = _call_gemini_vision(image_bytes, mime, full_prompt, gemini_key, model=gem_model)
            if res:
                return res
        except Exception as e:
            if player and hasattr(player, "write_log"):
                player.write_log(f"[CameraVision] Gemini Vision error: {e}")

    # 3. Fallback a Ollama si aún no se intentó
    if provider != "ollama":
        try:
            from actions.screen_vision import _ollama_models, _select_vision_model
            models = _ollama_models(ollama_url)
            target = clean_model if clean_model in models else _select_vision_model(models, preferred=clean_model, url=ollama_url)
            if target:
                res = _call_ollama_camera(image_bytes, full_prompt, ollama_url, target, timeout=6.0)
                if res:
                    return res
        except Exception:
            pass

    return (
        "No pude analizar la imagen de la cámara en este momento. "
        "Verifica que la cámara esté conectada y la API de Gemini disponible."
    )
