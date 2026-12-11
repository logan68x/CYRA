"""Síntesis reutilizable de la voz configurada de CYRA a un archivo de audio."""
from __future__ import annotations

import asyncio
import base64
import json
import shutil
import subprocess
import sys
import wave
import threading
import time
import hashlib
import logging
import math
import re

_client_lock = threading.Lock()
_cached_client = None
_cached_api_key = None
_quota_until = {}
_quota_info = {}
_quota_lock = threading.Lock()


class KoreTtsError(RuntimeError):
    def __init__(self, message, info):
        super().__init__(message)
        self.info = info


def _tts_error_info(error, model):
    """Keep service diagnostics, never prompts, credentials or project identifiers."""
    raw = getattr(error, 'response_json', None) or getattr(error, 'body', None)
    data = raw.get('error', raw) if isinstance(raw, dict) else {}
    if not isinstance(data, dict):
        data = {}
    code = getattr(error, 'status_code', None) or getattr(error, 'code', None) or data.get('code')
    try:
        code = int(code)
    except (TypeError, ValueError):
        code = 429 if 'RESOURCE_EXHAUSTED' in str(error).upper() or re.search(r'\b429\b', str(error)) else None
    info = {'model': model, 'code': code, 'status': str(data.get('status') or '')[:80],
            'retrySeconds': None, 'violations': [], 'reasons': []}
    for item in data.get('details') or []:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get('reason'), str):
            info['reasons'].append(item['reason'][:120])
        delay = item.get('retryDelay')
        if isinstance(delay, str) and re.fullmatch(r'\d+(?:\.\d+)?s', delay):
            info['retrySeconds'] = max(1, math.ceil(float(delay[:-1])))
        for violation in item.get('violations') or []:
            if isinstance(violation, dict):
                info['violations'].append({key: str(violation[key])[:200] for key in
                                          ('quotaMetric', 'quotaId', 'quotaValue') if key in violation})
    if info['retrySeconds'] is None:
        response = getattr(error, 'response', None)
        headers = getattr(response, 'headers', None)
        delay = headers.get('Retry-After') if headers is not None else None
        try:
            info['retrySeconds'] = max(1, math.ceil(float(delay)))
        except (TypeError, ValueError):
            pass
    return info


def _quota_message(info, remaining):
    violations = info.get('violations') or []
    if violations and all(v.get('quotaValue') == '0' for v in violations):
        return 'Google informa cuota TTS asignada igual a cero para este modelo. Revisá la disponibilidad y los límites del proyecto en AI Studio.'
    if info.get('retrySeconds') is None:
        return f'Google alcanzó un límite de cuota TTS (429). Pausé los intentos durante unos {max(1, math.ceil(remaining))} segundos para no insistir. Google no indicó cuándo se restablecerá la cuota; la respuesta sigue disponible en texto.'
    return f'Google alcanzó un límite de cuota TTS (429). Reintentá en unos {max(1, math.ceil(remaining))} segundos. La conversación Live puede seguir disponible.'

def _get_genai_client(api_key: str):
    global _cached_client, _cached_api_key
    with _client_lock:
        if _cached_client is not None and _cached_api_key == api_key:
            return _cached_client
        from google import genai
        # Interactions retries 429 by default, including long Retry-After sleeps.
        # Surface quota/server errors immediately; our caller handles quota cooldown.
        _cached_client = genai.Client(api_key=api_key, http_options={
            "timeout": 15000,
            "retry_options": {"attempts": 1, "http_status_codes": [408]},
        })
        _cached_api_key = api_key
        return _cached_client
from pathlib import Path
from typing import Any

from core.voice_router import load_voice_policy, resolve_voice


BASE_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
LEGACY_EDGE_VOICE = {
    "Aoede": "es-MX-DaliaNeural",
    "Kore": "es-AR-ElenaNeural",
    "Leda": "es-AR-ElenaNeural",
    "Zephyr": "es-CO-SalomeNeural",
    "Charon": "es-MX-JorgeNeural",
    "Puck": "es-ES-AlvaroNeural",
    "Fenrir": "es-AR-TomasNeural",
    "Orus": "es-CL-LorenzoNeural",
}


def _usable_credential(value) -> bool:
    return isinstance(value, str) and bool(value.strip()) and not value.strip().startswith("ENV:")


def _config() -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    for filename in ("cyra_config.json", "api_keys.json"):
        path = BASE_DIR / "config" / filename
        try:
            if path.is_file():
                cfg.update(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            pass
    if not cfg.get("cyra_voice"):
        cfg["cyra_voice"] = "Kore"
    if not cfg.get("voice_provider"):
        cfg["voice_provider"] = "gemini"
    # Integración: preferencias del agente de voz KORE (Vault) — identidad/idioma/sarcasmo.
    try:
        from agent.voice_config import get_full_config
        vc = get_full_config()
        if vc.get("voice_identity"):
            cfg["cyra_voice"] = str(vc["voice_identity"]).strip() or cfg["cyra_voice"]
        cfg["sarcasm_level"] = int(vc.get("sarcasm_level") or 0)
        _lang = str(vc.get("language") or "")
        if _lang.startswith("es"):
            cfg["tts_lang"] = "es"
    except Exception:
        cfg.setdefault("sarcasm_level", 0)
    # Use the same resolved credentials as Live: encrypted storage and ENV
    # references must work here too. Empty secure-store entries never erase a key.
    registry = None
    try:
        from core.config_registry import get_registry
        registry = get_registry()
    except Exception:
        pass
    for service in ("gemini_api_key", "openrouter_api_key"):
        credential = None
        if registry is not None:
            try:
                credential = registry.get_secret(service)
            except Exception:
                pass
        if not _usable_credential(credential):
            try:
                from core.credential_manager import get_cyra_credential
                credential = get_cyra_credential(service)
            except Exception:
                credential = None
        if not _usable_credential(credential):
            credential = cfg.get(service)
        cfg[service] = str(credential).strip() if _usable_credential(credential) else ""
    if str(cfg.get("cyra_voice") or "").casefold() == "kore":
        cfg["cyra_voice"] = "Kore"
    return cfg


def _write_pcm_wave(path: Path, pcm: bytes) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(24000)
        output.writeframes(pcm)


# Modelos TTS dedicados, en orden de preferencia.
# gemini-2.5-flash-preview-tts  : más natural, soportado actualmente.
# gemini-2.5-flash-tts          : alias estable.
# gemini-2.5-flash-lite-tts-preview: lite/económico.
# gemini-2.5-pro-preview-tts   : mayor calidad, mayor latencia.
GEMINI_TTS_MODELS = (
    "gemini-2.5-flash-preview-tts",
    "gemini-2.5-flash-tts",
    "gemini-2.5-flash-lite-tts-preview",
    "gemini-2.5-pro-preview-tts",
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
)


def _gemini38_tts(client, model: str, text: str, voice: str, destination: Path, style: str, lang: str) -> None:
    # extra_body preserves speech_metadata with SDK versions predating its schema.
    language = "portugués de Brasil" if str(lang).lower() == "pt" else "español latino argentino, acento rioplatense natural"
    metadata = f"Habla en {language}. {style.strip()} Lee exactamente el texto, sin agregar frases."
    response = client.interactions.create(
        model=model,
        input=text.strip(),
        response_format={"type": "audio"},
        generation_config={"speech_config": [{"voice": voice}]},
        store=False,
        timeout=20.0,
        extra_body={"input": [{"type": "user_input", "content": [{
            "type": "text", "text": text.strip(),
            "annotations": [{"type": "speech_metadata", "style": metadata}],
        }]}]},
    )
    output = getattr(response, "output_audio", None)
    data = getattr(output, "data", None)
    if not data:
        raise RuntimeError(f"{model}: respuesta sin audio")
    audio = base64.b64decode(data, validate=True) if isinstance(data, str) else bytes(data)
    # Interactions unary responses contain WAV; never wrap its header as PCM.
    if not audio.startswith(b"RIFF"):
        raise RuntimeError(f"{model}: formato de audio inesperado")
    import io
    with wave.open(io.BytesIO(audio), "rb") as wav:
        if not wav.getnframes():
            raise RuntimeError(f"{model}: audio vacío")
    destination.write_bytes(audio)


def _gemini_tts(text: str, voice: str, destination: Path, cfg: dict[str, Any], style: str, lang: str = "es") -> None:
    from google import genai
    from google.genai import types

    api_key = str(cfg.get("gemini_api_key") or "").strip()
    if not api_key or "DUMMY" in api_key.upper() or "FAKE" in api_key.upper():
        raise RuntimeError("Gemini API key no configurada o inválida")
    quota_key = (hashlib.sha256(api_key.encode()).digest(), str(cfg.get("gemini_tts_model") or GEMINI_TTS_MODELS[0]).strip())
    with _quota_lock:
        remaining = _quota_until.get(quota_key, 0) - time.monotonic()
        info = _quota_info.get(quota_key, {})
    if remaining > 0:
        raise KoreTtsError(_quota_message(info, remaining), info)
    client = _get_genai_client(api_key)

    # Idioma y código
    # NOTA: es-419 es rechazado por algunos modelos Gemini; usar es-US como fallback estable.
    if str(lang or "").lower() == "pt":
        lang_code = "pt-BR"
    else:
        lang_code = "es-US"

    selected_voice = voice or "Kore"
    if selected_voice.casefold() == "kore":
        selected_voice = "Kore"

    # Cadena de modelos TTS dedicados (mejor → fallback)
    configured_model = str(cfg.get("gemini_tts_model") or "").strip()
    candidate_models = list(GEMINI_TTS_MODELS)
    if configured_model:
        candidate_models = [configured_model]

    # Gemini TTS interpreta instrucciones de estilo si van antes del texto.
    tts_input = f"{style.strip()}\n\n{text.strip()}" if str(style or "").strip() else text.strip()
    last_exc: Exception | None = None
    for tts_model in candidate_models:
        try:
            if tts_model in {"gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"}:
                _gemini38_tts(client, tts_model, text, selected_voice, destination, style, lang)
                return
            res = client.models.generate_content(
                model=tts_model,
                contents=tts_input,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                voice_name=selected_voice
                            )
                        ),
                        language_code=lang_code,
                    ),
                    http_options=types.HttpOptions(timeout=12000),
                ),
            )
            pcm = None
            if res.candidates and res.candidates[0].content and res.candidates[0].content.parts:
                for part in res.candidates[0].content.parts:
                    if getattr(part, "inline_data", None) and getattr(part.inline_data, "data", None):
                        pcm = part.inline_data.data
                        break
            if not pcm:
                raise RuntimeError(f"{tts_model}: respuesta sin audio PCM")
            _write_pcm_wave(destination, pcm)
            return  # Éxito: audio Kore generado
        except Exception as exc:
            last_exc = exc
            info = _tts_error_info(exc, tts_model)
            logging.getLogger(__name__).warning('Kore TTS diagnostic: %s', json.dumps(info, ensure_ascii=True))
            if info['code'] == 429:
                delay = info['retrySeconds'] or 60
                with _quota_lock:
                    _quota_until[quota_key] = time.monotonic() + delay
                    _quota_info[quota_key] = info
                raise KoreTtsError(_quota_message(info, delay), info) from exc
            if info['code'] in {401, 403} or any(reason.startswith('API_KEY_') for reason in info['reasons']):
                raise KoreTtsError(f"Google rechazó el acceso a Kore ({info['code']}). Revisá los permisos y restricciones de la clave; no es un aviso de cuota.", info) from exc
            # Continuar al siguiente modelo o fallback
            continue

    raise RuntimeError(f"Gemini TTS ({selected_voice}, {lang_code}) falló: {last_exc}")


def gemini_tts_kore_with_fallback(
    text: str,
    voice: str,
    destination: Path,
    cfg: dict[str, Any],
    style: str,
    lang: str | None = None,
) -> str:
    """Ejecuta Gemini TTS manteniendo la voz Kore y rotando solo entre modelos TTS ante 429."""
    primary_model = str(cfg.get("gemini_tts_model") or GEMINI_TTS_MODELS[0]).strip()
    candidates = [primary_model] + [m for m in GEMINI_TTS_MODELS if m != primary_model]
    last_exc: Exception | None = None
    for idx, model_name in enumerate(candidates):
        attempt_cfg = cfg if idx == 0 else {**cfg, "gemini_tts_model": model_name}
        try:
            if lang is None:
                _gemini_tts(text, voice, destination, attempt_cfg, style)
            else:
                _gemini_tts(text, voice, destination, attempt_cfg, style, lang=lang)
            return model_name
        except KoreTtsError as exc:
            last_exc = exc
            code = (exc.info or {}).get("code") if isinstance(exc.info, dict) else None
            if code == 429 and idx + 1 < len(candidates):
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No se pudo sintetizar la voz Kore en ningún modelo Gemini TTS.")


async def _edge_tts(text: str, voice: str, destination: Path, lang: str = "es") -> None:
    import edge_tts

    if str(lang or "").lower() == "pt":
        edge_voice = "pt-BR-FranciscaNeural"
    else:
        edge_voice = LEGACY_EDGE_VOICE.get(voice, voice)
        if "Neural" not in str(edge_voice):
            edge_voice = "es-AR-ElenaNeural"
    await edge_tts.Communicate(text, voice=edge_voice).save(str(destination))


def _system_tts(text: str, destination: Path) -> None:
    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($args[0])); "
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.SetOutputToWaveFile($args[1]); $s.Speak($t); $s.Dispose()"
    )
    completed = subprocess.run(
        ["powershell", "-WindowStyle", "Hidden", "-Command", script, encoded, str(destination)],
        capture_output=True,
        timeout=90,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if completed.returncode != 0 or not destination.is_file() or not destination.stat().st_size:
        raise RuntimeError("La voz del sistema no pudo generar audio")


def _run_coro_sync(coro):
    """Ejecuta una corrutina de forma segura incluso si ya hay un event loop activo."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="cyra_tts_async") as pool:
        return pool.submit(asyncio.run, coro).result(timeout=45)


def _openai_tts(text: str, voice: str, destination: Path, cfg: dict) -> None:
    """Sintetiza audio usando OpenAI Audio Speech API si existe clave configurada."""
    api_key = str(cfg.get("openai_api_key") or "").strip()
    if not api_key:
        try:
            from core.config_registry import get_secret
            api_key = str(get_secret("openai_api_key", "") or "").strip()
        except Exception:
            api_key = ""
    if not api_key:
        raise RuntimeError("Falta openai_api_key para proveedor OpenAI TTS.")
    import urllib.request
    allowed = {"alloy", "ash", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer"}
    selected = voice.lower() if str(voice or "").lower() in allowed else "nova"
    payload = json.dumps({
        "model": str(cfg.get("openai_tts_model") or "gpt-4o-mini-tts"),
        "input": text,
        "voice": selected,
        "response_format": "mp3",
    }).encode("utf-8")
    req = urllib.request.Request(
        "https://api.openai.com/v1/audio/speech",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        destination.write_bytes(resp.read())


def synthesize_cyra_voice(
    text: str,
    output_dir: str | Path,
    *,
    style: str = "Voz KORE en español latino argentino, con tono sarcástico, irónico y mordaz; ritmo ágil y expresivo.",
    force_provider: str | None = None,
    force_voice: str | None = None,
    lang: str = "es",
) -> dict[str, Any]:
    """Genera una narración persistente usando la voz elegida en Ajustes de CYRA."""
    transcript = str(text or "").strip()
    if not transcript:
        return {"ok": False, "error": "Falta el texto que CYRA debe narrar."}
    if len(transcript) > 1200:
        return {"ok": False, "error": "La narración es demasiado larga para un Reel (máximo 1200 caracteres)."}
    target_dir = Path(output_dir).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    cfg = _config()
    # Integración: tono sarcástico KORE configurable (estilo inyectado a Gemini TTS).
    sarcasm = max(0, min(5, int(cfg.get("sarcasm_level", 4) or 0)))
    if sarcasm > 0 and "sarcástico" not in style and str(lang).lower().startswith("es"):
        # Preserve the caller's language and reading instructions.
        style = style.strip() + (
            f"\nTono sarcástico e irónico (intensidad {sarcasm}/5), "
            "sin cambiar el idioma ni el texto solicitado."
        )
    resolved = resolve_voice(cfg)
    policy = load_voice_policy()
    selected_provider = str(force_provider or resolved["provider"])
    selected_voice = str(force_voice or resolved["voice"])
    providers = [selected_provider] + [item for item in policy["provider_priority"] if item != selected_provider]
    if selected_provider == "gemini" and selected_voice.casefold() == "kore":
        selected_voice = "Kore"
        providers = ["gemini"]
    errors: list[str] = []

    for provider in providers:
        try:
            if provider == "gemini":
                voice = selected_voice if selected_provider == provider else policy["default_voice"][provider]
                destination = target_dir / "CYRA-narracion.wav"
                if voice.casefold() == "kore":
                    gemini_tts_kore_with_fallback(transcript, voice, destination, cfg, style, lang=lang)
                else:
                    _gemini_tts(transcript, voice, destination, cfg, style, lang=lang)
            elif provider == "openai":
                voice = selected_voice if selected_provider == provider else policy["default_voice"].get("openai", "nova")
                destination = target_dir / "CYRA-narracion-openai.mp3"
                _openai_tts(transcript, voice, destination, cfg)
            elif provider == "edge":
                voice = selected_voice if selected_provider == provider or selected_voice in LEGACY_EDGE_VOICE else policy["default_voice"][provider]
                destination = target_dir / "CYRA-narracion.mp3"
                _run_coro_sync(_edge_tts(transcript, voice, destination, lang=lang))
            elif provider == "system":
                voice = "default"
                destination = target_dir / "CYRA-narracion-sistema.wav"
                _system_tts(transcript, destination)
            else:
                continue
            if destination.is_file() and destination.stat().st_size:
                return {
                    "ok": True,
                    "file": str(destination),
                    "provider": provider,
                    "voice": voice,
                    "requested_provider": selected_provider,
                    "requested_voice": selected_voice,
                    "fallback": provider != selected_provider,
                }
        except Exception as exc:
            errors.append(f"{provider}: {exc}")
    return {"ok": False, "error": "No se pudo generar la voz de CYRA. " + " | ".join(errors)}


def synthesize_whatsapp_voice_note(text: str, output_dir: str | Path, lang: str = "es") -> dict[str, Any]:
    """Genera una nota de WhatsApp con Kore en el idioma indicado (es/portugués)."""
    if str(lang or "").lower() == "pt":
        style = (
            "Habla exclusivamente en portugués de Brasil, con acento brasileño natural. "
            "Voz cálida, natural e breve; ritmo de mensagem de WhatsApp. "
            "Leia exatamente o texto, sem adicionar introduções nem despedidas."
        )
    else:
        style = (
            "Habla exclusivamente con la voz oficial KORE de Gemini en español latino argentino porteño natural. "
            "Tono femenino expresivo, ágil, marcadamente sarcástico, irónico y mordaz característico de CYRA; ritmo fluido y natural de nota de voz de WhatsApp. "
            "Lee exactamente el texto, sin agregar introducciones, saludos ni despedidas no solicitadas."
        )
    result = synthesize_cyra_voice(
        text,
        output_dir,
        style=style,
        force_provider="gemini",
        force_voice="Kore",
        lang=lang,
    )
    if not result.get("ok"):
        return result

    source = Path(str(result.get("file") or "")).resolve()
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"ok": False, "error": "FFmpeg no está disponible para convertir la voz a OGG/Opus."}

    destination = Path(output_dir).expanduser().resolve() / "CYRA-WhatsApp.ogg"
    completed = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-threads", "2",
            "-i", str(source),
            "-vn",
            "-c:a", "libopus",
            "-b:a", "32k",
            "-vbr", "on",
            "-ar", "48000",
            "-ac", "1",
            "-application", "voip",
            str(destination),
        ],
        capture_output=True,
        text=True,
        timeout=90,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if completed.returncode != 0 or not destination.is_file() or not destination.stat().st_size:
        detail = (completed.stderr or completed.stdout or "conversión sin salida").strip()
        return {"ok": False, "error": f"No se pudo convertir la voz a OGG/Opus: {detail}"}

    return {
        **result,
        "file": str(destination),
        "source_file": str(source),
        "format": "ogg/opus",
        "whatsapp_voice_note": True,
    }
