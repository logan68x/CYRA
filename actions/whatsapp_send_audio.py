# -*- coding: utf-8 -*-
"""
whatsapp_send_audio.py — Wrapper para envío de notas de voz/audios en WhatsApp Web.
Redirige a la función principal de whatsapp.py con action='send_audio'.
"""
from pathlib import Path
import sys

_BASE = Path(__file__).resolve().parent.parent
if str(_BASE) not in sys.path:
    sys.path.insert(0, str(_BASE))

from actions.whatsapp import whatsapp


def whatsapp_send_audio(parameters: dict, player=None) -> str:
    """
    Envía un archivo de audio a un contacto vía WhatsApp Web.
    
    Parámetros esperados:
        receiver (str): Nombre del contacto o número de teléfono.
        audio_path (str): Ruta al archivo de audio (.mp3, .ogg, .wav, .m4a, .opus).
        caption (str, opcional): Texto adicional.
    """
    params = dict(parameters)
    params["action"] = "send_audio"
    
    # Normalización de parámetros de ruta de audio
    audio_path = (
        params.get("audio_path")
        or params.get("audio_file")
        or params.get("file")
        or params.get("path")
    )
    if audio_path:
        params["audio_path"] = audio_path

    return whatsapp(params, player=player)
