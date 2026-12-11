"""Bounded, non-blocking local PCM delivery to the optional 3D avatar.

Visual delivery must never stall the sound-device writer. Packets include the
estimated audible start time; old packets and interrupted turns are discarded.
"""
from __future__ import annotations
import base64
import json
import queue
import threading
import time


class AvatarAudioBridge:
    def __init__(self, evaluate_js):
        self._evaluate_js = evaluate_js
        self._queue = queue.Queue(maxsize=8)
        self._enabled = False
        self._generation = 0
        self._lock = threading.Lock()
        self._thread = None

    def set_enabled(self, enabled):
        with self._lock:
            self._enabled = bool(enabled)
            if self._enabled and self._thread is None:
                self._thread = threading.Thread(target=self._deliver, name='CYRA-avatar-audio', daemon=True)
                self._thread.start()
        self.reset()

    def reset(self):
        with self._lock:
            self._generation += 1
            while True:
                try: self._queue.get_nowait()
                except queue.Empty: break
            if self._thread is not None:
                self._queue.put_nowait({'type': 'reset', 'generation': self._generation})

    def submit(self, pcm, sample_rate, start_ms):
        if not self._enabled or sample_rate <= 0 or not pcm:
            return
        # Only PCM16 mono is accepted by the live audio route.
        if len(pcm) % 2 or len(pcm) > sample_rate * 2:
            return
        with self._lock:
            if not self._enabled:
                return
            if self._queue.full():
                # Drop the entire obsolete sequence; the renderer detects the new generation.
                self._generation += 1
                while True:
                    try: self._queue.get_nowait()
                    except queue.Empty: break
            self._queue.put_nowait({
                'type': 'pcm', 'generation': self._generation,
                'pcm': base64.b64encode(pcm).decode('ascii'),
                'sampleRate': int(sample_rate), 'startMs': float(start_ms),
                'durationMs': len(pcm) / (sample_rate * 2) * 1000,
            })

    def _deliver(self):
        while True:
            packet = self._queue.get()
            if packet['generation'] != self._generation:
                continue
            if packet['type'] == 'pcm' and (
                not self._enabled or time.time()*1000 > packet['startMs'] + packet['durationMs'] + 250
            ):
                continue
            try:
                self._evaluate_js('window.cyraPortrait && window.cyraPortrait.audio(' + json.dumps(packet) + ');')
            except Exception:
                # Losing visual feedback must not change sound playback.
                pass
