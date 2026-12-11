"""Connection maintenance for local-STT Live sessions; never reads the microphone."""
import asyncio

def idle_close(message):
 text=str(message or '').lower()
 return 'client inactivity' in text or 'closed due to inactivity' in text

async def send_idle_silence(session):
 from google.genai import types
 # Artificial silence only: no captured audio, user text or document data.
 await session.send_realtime_input(audio=types.Blob(data=bytes(3200),mime_type='audio/pcm;rate=16000'))
