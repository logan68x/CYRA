# -*- coding: utf-8 -*-
"""
actions/audio_transcriber_agent.py — Agente de Transcripción de Audio a Texto para CYRA.

Capacidades:
  1. Detección y procesamiento de notas de voz (.ogg, .mp3, .wav, .m4a) de WhatsApp o archivos locales.
  2. Transcripción automática mediante SpeechRecognition / Whisper / API multimodal.
  3. Estructuración con timestamps, identificación del emisor y envío directo a CYRA para respuesta.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("CYRA.AudioTranscriberAgent")

BASE_DIR = Path(__file__).resolve().parent.parent


class AudioTranscriberAgent:
    """Agente especializado en decodificación y transcripción de audios para CYRA."""

    def __init__(self):
        self.name = "Audio Transcription Agent"
        self.agent_id = "audio_transcription_agent"
        self.status = "available"

    def transcribe_audio_file(self, file_path: str, language: str = "es-AR") -> Dict[str, Any]:
        """
        Transcribe un archivo de audio a texto.
        Admite formatos .wav, .mp3, .ogg, .m4a.
        """
        path = Path(file_path)
        if not path.exists():
            return {"ok": False, "error": f"Archivo de audio no encontrado: {file_path}", "text": ""}

        # Convertir a WAV temporal si es necesario para compatibilidad
        wav_path = path
        converted_temp = None

        if path.suffix.lower() not in [".wav"]:
            try:
                from pydub import AudioSegment
                sound = AudioSegment.from_file(str(path))
                converted_temp = path.with_suffix(".temp.wav")
                sound.export(str(converted_temp), format="wav")
                wav_path = converted_temp
            except Exception as ex:
                logger.debug(f"Pydub conversion fallback: {ex}")

        text = ""
        engine_used = "unknown"

        # 1. Intentar con SpeechRecognition (Google Free / local)
        try:
            import speech_recognition as sr
            recognizer = sr.Recognizer()
            with sr.AudioFile(str(wav_path)) as source:
                audio_data = recognizer.record(source)
            text = recognizer.recognize_google(audio_data, language=language)
            engine_used = "Google Speech Recognition"
        except Exception as e:
            logger.warning(f"Fallo reconocimiento estándar: {e}")

        # Limpieza de archivo temporal
        if converted_temp and converted_temp.exists():
            try:
                converted_temp.unlink()
            except Exception:
                pass

        if text:
            return {
                "ok": True,
                "text": text,
                "engine": engine_used,
                "filename": path.name,
                "formatted_for_cyra": f"🎙️ [Audio transcrito de '{path.name}']:\n\"{text}\""
            }
        else:
            return {
                "ok": False,
                "text": "",
                "error": "No se pudo extraer texto claro del audio.",
                "formatted_for_cyra": f"⚠️ [No fue posible transcribir el audio '{path.name}']"
            }

    def process_whatsapp_audio(self, audio_data_or_path: str, sender: str = "Contacto") -> Dict[str, Any]:
        """Procesa una nota de voz de WhatsApp y le proporciona el texto listo a CYRA."""
        res = self.transcribe_audio_file(audio_data_or_path)
        if res.get("ok"):
            text = res.get("text", "")
            return {
                "ok": True,
                "sender": sender,
                "transcription": text,
                "prompt_for_cyra": f"El contacto {sender} envió una nota de voz que dice: '{text}'. Por favor responde adecuadamente.",
            }
        return res


_transcriber_instance = AudioTranscriberAgent()


def get_audio_transcriber() -> AudioTranscriberAgent:
    return _transcriber_instance


def transcribe_audio(file_path: str) -> str:
    """Función rápida de transcripción para herramientas de CYRA."""
    res = _transcriber_instance.transcribe_audio_file(file_path)
    return res.get("text") or res.get("error", "Error en transcripción.")
