# -*- coding: utf-8 -*-
"""
ollama_client.py — Cliente unificado para interactuar con Ollama Local.
Soporta modelos:
  - aratan/qwen3.7-abliterated-35b-q4:latest (Atención comercial, ventas y respuestas naturales)
  - qwen3-coder:latest (Lógica de código y estructuración)
  - ornith:35b (Razonamiento profundo)

v2.0 — Agregado:
  - query_ollama_chat(): consultas con historial de mensajes (formato messages[])
  - Mejor manejo de errores con mensajes descriptivos en español
  - Detección automática de modelos disponibles con fallback inteligente
"""

import json
import urllib.request
import urllib.error
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
API_FILE = BASE_DIR / "config" / "api_keys.json"

DEFAULT_OLLAMA_URL      = "http://localhost:11434"
DEFAULT_COGNITIVE_MODEL = "aratan/qwen3.7-abliterated-35b-q4:latest"
DEFAULT_CODER_MODEL     = "qwen3-coder:latest"
DEFAULT_REASONER_MODEL  = "ornith:35b"

# Modelos de fallback rápidos (si el 35B tarda demasiado, usar estos primero)
FAST_FALLBACK_MODELS = ["qwen3:8b", "llama3.2:3b", "deepseek-r1:8b"]


def get_ollama_config() -> dict:
    """Lee la configuración de Ollama desde api_keys.json."""
    if not API_FILE.exists():
        return {}
    try:
        return json.loads(API_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _build_error_message(context: str, error: Exception, url: str = "") -> str:
    """Construye un mensaje de error descriptivo en español."""
    err_str = str(error)

    if "Connection refused" in err_str or "WinError 10061" in err_str:
        return (
            f"❌ [{context}] Ollama no está corriendo. "
            f"Inicia Ollama con 'ollama serve' y verifica que esté en {url or DEFAULT_OLLAMA_URL}."
        )
    if "timed out" in err_str.lower() or "timeout" in err_str.lower():
        return (
            f"⏱️ [{context}] Tiempo de espera agotado. "
            "El modelo puede estar cargando o la consulta es muy larga. Intenta de nuevo en unos segundos."
        )
    if "404" in err_str:
        return (
            f"🔍 [{context}] Modelo no encontrado. "
            "Verifica el nombre del modelo con 'ollama list' y actualiza la configuración."
        )
    if "HTTP Error" in err_str:
        return f"🌐 [{context}] Error HTTP al comunicarse con Ollama: {err_str}"

    return f"⚠️ [{context}] Error inesperado: {err_str}"


def query_ollama(
    prompt: str,
    model: str = None,
    system_prompt: str = None,
    temperature: float = 0.7,
    json_mode: bool = False,
    timeout: int = 120,
    fast_mode: bool = False
) -> str:
    """
    Envía un prompt a Ollama local (modo generación simple).
    
    Args:
        prompt (str): El mensaje o consulta del usuario.
        model (str): Nombre del modelo. Si es None, usa ollama_model_cognitive del config.
        system_prompt (str): Prompt de sistema opcional.
        temperature (float): Creatividad / temperatura.
        json_mode (bool): Fuerza salida en JSON estructurado si el modelo lo soporta.
        timeout (int): Tiempo límite de la petición en segundos (default 120 para modelos grandes).
        fast_mode (bool): Si True, usa modelos ligeros (8B) para respuestas rápidas.
        
    Returns:
        str: Respuesta en texto del modelo o mensaje de error explicativo.
    """
    cfg        = get_ollama_config()
    ollama_url = cfg.get("ollama_url", DEFAULT_OLLAMA_URL).rstrip("/")
    
    # Si fast_mode, intentar primero con un modelo rápido disponible
    if fast_mode:
        available    = check_ollama_status().get("models", [])
        target_model = model
        for fm in FAST_FALLBACK_MODELS:
            if any(fm in m for m in available):
                target_model = fm
                break
        if not target_model:
            target_model = model or cfg.get("ollama_model_cognitive", DEFAULT_COGNITIVE_MODEL)
    else:
        target_model = model or cfg.get("ollama_model_cognitive", DEFAULT_COGNITIVE_MODEL)

    endpoint = f"{ollama_url}/api/generate"
    
    payload = {
        "model":       target_model,
        "prompt":      prompt,
        "temperature": temperature,
        "stream":      False
    }
    
    if system_prompt:
        payload["system"] = system_prompt
        
    if json_mode:
        payload["format"] = "json"

    data_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data_bytes,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            res_json      = json.loads(resp.read().decode("utf-8"))
            response_text = res_json.get("response", "")
            if not response_text:
                return "⚠️ Respuesta vacía recibida de Ollama. El modelo puede no haber generado texto."
            return response_text.strip()
    except urllib.error.URLError as e:
        return _build_error_message("Ollama generate", e, ollama_url)
    except Exception as e:
        return _build_error_message(f"Ollama generate/{target_model}", e)


def query_ollama_chat(
    messages: list[dict],
    model: str = None,
    system_prompt: str = None,
    temperature: float = 0.7,
    timeout: int = 180,
) -> str:
    """
    Envía una conversación con historial a Ollama usando el endpoint /api/chat.
    
    Permite mantener contexto multi-turno en el formato de mensajes estándar.
    
    Args:
        messages (list[dict]): Lista de mensajes con formato:
                               [{"role": "user"|"assistant", "content": "..."}]
        model (str): Nombre del modelo. Si es None, usa ollama_model_cognitive del config.
        system_prompt (str): Prompt de sistema (se agrega antes de los mensajes).
        temperature (float): Creatividad del modelo.
        timeout (int): Tiempo límite en segundos.
        
    Returns:
        str: Respuesta del modelo o mensaje de error.

    Ejemplo de uso:
        history = [
            {"role": "user",      "content": "¿Cuánto es 2+2?"},
            {"role": "assistant", "content": "4"},
            {"role": "user",      "content": "¿Y 4+4?"},
        ]
        resp = query_ollama_chat(history)
    """
    cfg        = get_ollama_config()
    ollama_url = cfg.get("ollama_url", DEFAULT_OLLAMA_URL).rstrip("/")
    model      = model or cfg.get("ollama_model_cognitive", DEFAULT_COGNITIVE_MODEL)

    endpoint = f"{ollama_url}/api/chat"

    # Construir lista de mensajes con system si fue provisto
    chat_messages = []
    if system_prompt:
        chat_messages.append({"role": "system", "content": system_prompt})
    chat_messages.extend(messages)

    payload = {
        "model":       model,
        "messages":    chat_messages,
        "temperature": temperature,
        "stream":      False
    }

    data_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data_bytes,
        headers={"Content-Type": "application/json"},
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            res_json = json.loads(resp.read().decode("utf-8"))
            # El endpoint /api/chat devuelve el campo message.content
            message      = res_json.get("message", {})
            response_text = message.get("content", "")
            if not response_text:
                return "⚠️ Respuesta vacía recibida del modelo de chat Ollama."
            return response_text.strip()
    except urllib.error.URLError as e:
        return _build_error_message("Ollama chat", e, ollama_url)
    except Exception as e:
        return _build_error_message(f"Ollama chat/{model}", e)


def check_ollama_status() -> dict:
    """Verifica si Ollama está en ejecución y devuelve los modelos instalados."""
    cfg        = get_ollama_config()
    ollama_url = cfg.get("ollama_url", DEFAULT_OLLAMA_URL).rstrip("/")
    endpoint   = f"{ollama_url}/api/tags"

    try:
        req = urllib.request.Request(endpoint, method="GET")
        with urllib.request.urlopen(req, timeout=4) as resp:
            data   = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name") for m in data.get("models", [])]
            return {
                "status": "online",
                "url":    ollama_url,
                "models": models
            }
    except Exception as e:
        return {
            "status": "offline",
            "url":    ollama_url,
            "error":  str(e),
            "models": []
        }


def list_installed_models() -> list[str]:
    """Devuelve la lista de modelos instalados en Ollama, o lista vacía si está offline."""
    return check_ollama_status().get("models", [])
