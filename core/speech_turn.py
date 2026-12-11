"""Join decoder fragments into a user's turn, measured in captured audio time."""
import numpy as np
from collections import deque


class SpeechTurn:
    def __init__(self, rate, grace=.8):
        self.rate = rate
        self.grace = grace
        self.noise = 40.
        self.reset()

    def reset(self):
        self.parts = []
        self.audio_time = 0.
        self.deadline = None
        self.partial = ''
        self.voiced = False
        self.recent_levels = deque(maxlen=12)

    def feed(self, block, partial='', final_text='', complete=False):
        samples = np.frombuffer(block, np.int16).astype(float)
        rms = float(np.sqrt(np.mean(samples*samples))) if len(samples) else 0.
        self.recent_levels.append(rms)
        self.audio_time += len(samples)/self.rate
        self.partial = partial
        if complete:
            # Vosk has just detected trailing silence; calibrate background level.
            self.noise = max(20., min(self.recent_levels))
        elif not partial and not self.parts:
            self.noise = .98*self.noise + .02*rms
        self.voiced = rms > max(90., 2.5*self.noise)
        if final_text.strip():
            self.parts.append(final_text.strip())
            self.deadline = self.audio_time+self.grace
        if self.parts and (partial or self.voiced):
            self.deadline = self.audio_time+self.grace

    def ready(self):
        return bool(self.parts and not self.partial and not self.voiced and
                    self.deadline is not None and self.audio_time >= self.deadline)

    def finish(self):
        text = ' '.join(self.parts).strip()
        self.reset()
        return text
