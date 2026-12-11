# -*- coding: utf-8 -*-
"""
core/interlocutor_tracker.py — Identificación continua del interlocutor de CYRA.

CYRA debe saber SIEMPRE quién le habla y si el usuario está dialogando con
otras personas. Este módulo unifica tres fuentes pasivas y no bloqueantes:

1. VOZ — durante la captura del micrófono se bufferan frases y se verifican
   contra los perfiles de actions.speaker_guard (resemblyzer local) SIN
   bloquear la orden (a diferencia del modo "gate", que retiene el audio).
2. CÁMARA — cuando el streaming de webcam está activo, se analizan frames
   espaciados: detección Haar + embeddings ArcFace (core.biometric_auth)
   contra las plantillas enroladas.
3. CONVERSACIÓN — participantes reportados por canales (WhatsApp/Telegram)
   para saber con quién más dialoga el usuario.

Todo falla en silencio: si faltan dependencias o perfiles, el tracker sigue
operando y simplemente no identifica. Nunca interrumpe el flujo de CYRA.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Optional

import numpy as np


_SAMPLE_RATE = 16000
_VOICE_SILENCE_CHUNKS = 38       # ~0.75 s de silencio a chunks de 20 ms
_VOICE_MIN_SECONDS = 0.8
_VOICE_MAX_SECONDS = 12.0
_VOICE_RMS_FLOOR = 0.012
_VOICE_MIN_INTERVAL = 6.0        # s entre verificaciones de voz
_FACE_MIN_INTERVAL = 10.0        # s entre análisis de cámara
_INTERLOCUTOR_HOLD = 90.0        # s que se conserva al último interlocutor


class InterlocutorTracker:
    """Rastrea quién habla con CYRA y con quién más dialoga el usuario."""

    def __init__(self, engine=None, speaker_guard=None, on_event: Optional[Callable] = None):
        """
        engine: ContextualInjectionEngine (recibe interlocutor/participantes).
        speaker_guard: SpeakerGuard compartido (perfiles de voz enrolados).
        on_event: callback opcional on_event(kind, payload) para la UI/log.
        """
        self.engine = engine
        self.guard = speaker_guard
        self._on_event = on_event or (lambda kind, payload: None)

        self._lock = threading.RLock()
        self._pre_roll: deque[bytes] = deque(maxlen=22)
        self._utterance = bytearray()
        self._in_speech = False
        self._silent_chunks = 0
        self._voice_busy = False
        self._face_busy = False
        self._last_voice_check = 0.0
        self._last_face_check = 0.0

        # Estado vigente
        self._interlocutor: Optional[dict] = None       # {'id','name','type','confidence','at'}
        self._others: dict[str, dict] = {}              # id -> {'name','type','last_seen'}
        self.enabled = True

    # ------------------------------------------------------------------
    # API pública
    # ------------------------------------------------------------------

    def attach_engine(self, engine) -> None:
        self.engine = engine

    def snapshot(self) -> dict:
        """Estado actual: interlocutor + otras personas vistas/escuchadas."""
        with self._lock:
            interlocutor = dict(self._interlocutor) if self._interlocutor else None
            others = [dict(v) for v in self._others.values()]
        return {"interlocutor": interlocutor, "others": others}

    def clear_current(self, reason="Identity not verified") -> None:
        with self._lock:
            self._interlocutor = None
        if self.engine is not None:
            self.engine.set_current_interlocutor(None)
        self._on_event("interlocutor_unknown", {"reason": reason})

    def note_message_participant(self, participant_id: str, name: str = "",
                                 channel: str = "") -> None:
        """Registra un participante visto en un canal (WhatsApp/Telegram)."""
        pid = str(participant_id or "").strip()
        if not pid:
            return
        now = time.time()
        with self._lock:
            self._others[pid] = {
                "id": pid, "name": str(name or pid), "type": channel or "chat",
                "last_seen": now,
            }
        self._publish_participant({"id": pid, "name": str(name or pid),
                                   "type": channel or "chat"})

    def note_voice_identity(self, identity: dict) -> None:
        """Llamado cuando SpeakerGuard (modo gate) autoriza una voz."""
        if not isinstance(identity, dict) or not identity.get("recognized", True):
            return
        uid = str(identity.get("uid") or identity.get("id") or "")
        if not uid:
            return
        self._set_interlocutor({
            "id": uid,
            "name": str(identity.get("name") or "Usuario"),
            "type": "voice",
            "confidence": identity.get("confidence"),
        })

    # ------------------------------------------------------------------
    # Audio en tiempo real (identificación pasiva, sin gate)
    # ------------------------------------------------------------------

    def feed_audio_pcm(self, pcm: bytes) -> str:
        """Consume chunks PCM16 16 kHz del micrófono e identifica al hablante.

        A diferencia de SpeakerGuard.feed_realtime_pcm, esto NO retiene ni
        bloquea la orden: solo identifica. Devuelve un estado informativo.
        """
        if not self.enabled or self.guard is None:
            return "disabled"
        try:
            # status() probes Torch/Resemblyzer and may block in a Windows DLL
            # loader. The capture callback must only inspect in-memory metadata;
            # verify_pcm below loads the backend on the identification worker.
            if not self.guard.has_profiles():
                return "no-profiles"
        except Exception:
            return "unavailable"

        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        rms = float(np.sqrt(np.mean(samples * samples))) / 32768.0 if samples.size else 0.0
        voiced = rms >= _VOICE_RMS_FLOOR

        with self._lock:
            if self._voice_busy:
                return "busy"
            self._pre_roll.append(bytes(pcm))
            if not self._in_speech:
                if not voiced:
                    return "waiting"
                self._in_speech = True
                self._silent_chunks = 0
                self._utterance = bytearray().join(self._pre_roll)
            self._utterance.extend(pcm)
            self._silent_chunks = 0 if voiced else self._silent_chunks + 1
            duration = len(self._utterance) / (_SAMPLE_RATE * 2)
            done = (duration >= _VOICE_MIN_SECONDS and self._silent_chunks >= _VOICE_SILENCE_CHUNKS) \
                or duration >= _VOICE_MAX_SECONDS
            if not done:
                return "buffering"
            utterance = bytes(self._utterance)
            self._utterance.clear()
            self._pre_roll.clear()
            self._in_speech = False
            self._silent_chunks = 0

            now = time.time()
            if now - self._last_voice_check < _VOICE_MIN_INTERVAL:
                return "throttled"
            self._last_voice_check = now
            self._voice_busy = True

        def _identify() -> None:
            try:
                result = self.guard.verify_pcm(utterance)
                self._handle_voice_result(result)
            except Exception:
                pass
            finally:
                with self._lock:
                    self._voice_busy = False

        threading.Thread(target=_identify, name="CYRA-InterlocutorVoice", daemon=True).start()
        return "identifying"

    def _handle_voice_result(self, result: dict) -> None:
        if not isinstance(result, dict) or not result.get("ok"):
            return
        if result.get("recognized"):
            uid = str(result.get("uid") or "")
            self._set_interlocutor({
                "id": uid,
                "name": str(result.get("name") or "Usuario"),
                "type": "voice",
                "confidence": result.get("confidence"),
            })
        elif not result.get("recognized"):
            self.clear_current("Voice not recognized")

    # ------------------------------------------------------------------
    # Cámara en tiempo real (frames JPEG)
    # ------------------------------------------------------------------

    def feed_camera_frame(self, jpeg_bytes: bytes) -> str:
        """Analiza un frame JPEG de la webcam buscando caras enroladas.

        Espaciado por _FACE_MIN_INTERVAL; corre en hilo de fondo.
        """
        if not self.enabled or not jpeg_bytes:
            return "disabled"
        with self._lock:
            now = time.time()
            if self._face_busy or now - self._last_face_check < _FACE_MIN_INTERVAL:
                return "throttled"
            self._last_face_check = now
            self._face_busy = True
            frame = bytes(jpeg_bytes)

        def _identify() -> None:
            try:
                self._identify_faces(frame)
            except Exception:
                pass
            finally:
                with self._lock:
                    self._face_busy = False

        threading.Thread(target=_identify, name="CYRA-InterlocutorFace", daemon=True).start()
        return "identifying"

    def _identify_faces(self, jpeg_bytes: bytes) -> None:
        try:
            from core.face_identity import engine, match, gallery
            sample = engine().extract(jpeg_bytes)
            result = match(sample["embedding"], gallery()) if sample.get("status") == "face" else sample
            if result.get("status") == "identified":
                self._set_interlocutor({"id": result["uid"], "name": result["name"],
                                        "type": "face", "similarity": result.get("similarity")})
            else:
                self.clear_current(result.get("status", "unknown"))
        except Exception:
            self.clear_current("Face verification unavailable")

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    def _set_interlocutor(self, interlocutor: dict) -> None:
        now = time.time()
        with self._lock:
            prev = self._interlocutor
            interlocutor = dict(interlocutor, at=now)
            changed = not prev or prev.get("id") != interlocutor.get("id")
            self._interlocutor = interlocutor
            if prev and prev.get("id") and prev["id"] != interlocutor.get("id"):
                # El interlocutor anterior pasa a "otra persona presente"
                self._others[prev["id"]] = {
                    "id": prev["id"], "name": prev.get("name", "Usuario"),
                    "type": prev.get("type", "?"), "last_seen": prev.get("at", now),
                }
        if changed:
            if self.engine is not None:
                try:
                    self.engine.set_current_interlocutor({
                        "id": interlocutor["id"], "name": interlocutor["name"],
                        "type": interlocutor["type"],
                    })
                except Exception:
                    pass
            self._on_event("interlocutor", interlocutor)

    def _set_other(self, other: dict) -> None:
        if not other.get("id"):
            return
        with self._lock:
            if self._interlocutor and self._interlocutor.get("id") == other["id"]:
                return
            self._others[other["id"]] = dict(other, last_seen=time.time())
        self._publish_participant(other)

    def _publish_participant(self, p: dict) -> None:
        if self.engine is not None:
            try:
                self.engine.add_active_participant(p)
            except Exception:
                pass

    def prune_stale(self, max_age_seconds: float = 300.0) -> None:
        """Limpia 'otros' que no se ven/escuchan hace rato (llamar periódico)."""
        cutoff = time.time() - max_age_seconds
        removed = []
        with self._lock:
            for pid, data in list(self._others.items()):
                if float(data.get("last_seen") or 0) < cutoff:
                    removed.append(pid)
                    del self._others[pid]
        if removed:
            self._on_event("participants_pruned", {"ids": removed})


_INSTANCE: Optional[InterlocutorTracker] = None


def get_interlocutor_tracker(engine=None, speaker_guard=None, on_event=None) -> InterlocutorTracker:
    """Singleton del tracker; permite inyectar engine/guard tras crearlo."""
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = InterlocutorTracker(engine=engine, speaker_guard=speaker_guard,
                                        on_event=on_event)
    else:
        if engine is not None:
            _INSTANCE.attach_engine(engine)
        if speaker_guard is not None:
            _INSTANCE.guard = speaker_guard
    return _INSTANCE


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    events = []
    trk = InterlocutorTracker(on_event=lambda k, p: events.append((k, p)))
    trk.note_voice_identity({"recognized": True, "uid": "u1", "name": "Ana",
                             "confidence": 88.5})
    trk.note_message_participant("wa_555", "Pedro", "whatsapp")
    trk._set_other({"id": "face:desconocida", "name": "Persona", "type": "face"})
    snap = trk.snapshot()
    print("Interlocutor:", snap["interlocutor"])
    print("Otros:", [o["name"] for o in snap["others"]])
    print("Eventos:", [k for k, _ in events])
    assert snap["interlocutor"]["name"] == "Ana"
    assert any(o["id"] == "wa_555" for o in snap["others"])
    print("OK")
