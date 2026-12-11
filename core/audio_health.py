"""Health checks for CYRA's realtime microphone stream."""

from __future__ import annotations

import numpy as np


def normalize_capture_audio(samples, input_rate: int, output_rate: int = 16_000) -> np.ndarray:
    """Convierte captura nativa multicanal a PCM mono para Gemini.

    Algunos controladores Realtek abren a 16 kHz sin error pero entregan silencio.
    Capturar a su frecuencia nativa y remuestrear evita ese falso stream válido.
    """
    audio = np.asarray(samples)
    if audio.ndim > 1:
        audio = audio.astype(np.float32).mean(axis=1)
    else:
        audio = audio.astype(np.float32).reshape(-1)
    if not audio.size:
        return np.empty((0, 1), dtype=np.int16)

    source_rate = max(1, int(input_rate))
    target_rate = max(1, int(output_rate))
    if source_rate != target_rate:
        target_length = max(1, int(round(audio.size * target_rate / source_rate)))
        source_positions = np.arange(audio.size, dtype=np.float64)
        target_positions = np.linspace(0, audio.size - 1, target_length, dtype=np.float64)
        audio = np.interp(target_positions, source_positions, audio)
    return np.clip(np.rint(audio), -32768, 32767).astype(np.int16).reshape(-1, 1)


class MicrophoneSignalMonitor:
    """Detect a capture endpoint that only returns digital silence."""

    def __init__(
        self,
        sample_rate: int = 16_000,
        silence_seconds: float = 60.0,
        digital_silence_peak: int = 4,
    ) -> None:
        self.sample_rate = max(1, int(sample_rate))
        self.silence_frames = max(1, int(self.sample_rate * silence_seconds))
        self.digital_silence_peak = max(0, int(digital_silence_peak))
        self._silent_frames = 0
        self._warning_active = False

    def observe(self, samples) -> str | None:
        """Return ``silent`` or ``restored`` only when health state changes."""

        audio = np.asarray(samples)
        if audio.size == 0:
            return None

        peak = int(np.max(np.abs(audio.astype(np.int32))))
        frame_count = int(audio.shape[0]) if audio.ndim else 1

        if peak <= self.digital_silence_peak:
            self._silent_frames += frame_count
            if not self._warning_active and self._silent_frames >= self.silence_frames:
                self._warning_active = True
                return "silent"
            return None

        self._silent_frames = 0
        if self._warning_active:
            self._warning_active = False
            return "restored"
        return None
