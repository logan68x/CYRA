# -*- coding: utf-8 -*-
"""core/voice_manager.py - Gestión de voces (TTS) para CYRA.

Permite listar, seleccionar y previsualizar voces disponibles del sistema.
Soporta Microsoft Edge-TTS, Windows Speech API y Google Neural Voices.
"""

import subprocess
import json
import os
from pathlib import Path
from typing import List, Dict, Tuple

# Voz predeterminada de CYRA
DEFAULT_VOICE = "es-AR-ElenaNeural"

def list_available_voices() -> List[Dict]:
    """Lista todas las voces TTS disponibles en el sistema.
    
    Devuelve una lista de diccionarios con:
    - name: nombre técnico de la voz
    - display_name: nombre amigable para mostrar
    - language: código del idioma (ej. es-AR, en-US)
    - description: descripción corta
    """
    voices = []
    
    # 1. Voz predeterminada (Kore - personalizada)
    try:
        import edge_tts
        
        v2voicenames = list(edge_tts.list_voices())
        
        for voice in v2voicenames:
            if "es-AR" in voice or "es-MX" in voice or "en-GB" in voice:
                voices.append({
                    "name": voice["Name"],
                    "display_name": voice.get("Display", f"{voice['Gender']} {voice.get('Locale', 'Unknown')}"),
                    "language": voice.get("Locale", "unknown"),
                    "gender": voice.get("Gender", "Unknown")
                })
    except ImportError:
        print("[CYRA] edge-tts no instalado, usando solo voces locales.")
    
    # 2. Buscar en Google Cloud STS/Narrative (si está disponible)
    try:
        from google.cloud import texttospeech
        
        client = texttospeech.TextToSpeechClient()
        
        for language in client.list_languages():
            for voice in language.voice_list:
                voices.append({
                    "name": f"google-{voice.name}",
                    "display_name": voice.name,
                    "language": language.language_code,
                    "gender": voice.suffix if hasattr(voice, 'suffix') else "Unknown",
                    "provider": "Google Cloud"
                })
    except ImportError:
        pass
    
    # 3. Voz predeterminada para Windows (Speech API)
    voices.append({
        "name": "system-default",
        "display_name": "Voz Default del Sistema",
        "language": os.getenv("WINDIR", "C:\\Windows") + r"\System32\mmsys.cpl",
        "provider": "Windows Native"
    })
    
    # 4. Voz personalizada que se puede configurar (Kore)
    voices.append({
        "name": DEFAULT_VOICE,
        "display_name": f"{DEFAULT_VOICE} (Cyra)",
        "language": "cyra-custom",
        "provider": "CYRA Custom"
    })
    
    return voices
