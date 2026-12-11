"""Cooperative admission for background work; never kills threads or gates audio."""
from __future__ import annotations

import logging
import math
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass

log = logging.getLogger(__name__)
GIB = 1024 ** 3


@dataclass(frozen=True)
class ResourceSample:
    cpu_percent: float
    memory_percent: float
    available_bytes: int


class ResourceGovernor:
    """A process-wide pool shared by reports and WhatsApp background operations.

    A running operation keeps its slot until a safe boundary. Changing capacity
    never pretends an external request was cancelled or frees its slot early.
    """
    poll_seconds = 2.0
    recovery_seconds = 10.0
    stale_seconds = 10.0

    def __init__(self, *, clock=time.monotonic, sampler=None):
        self._clock = clock
        self._sampler = sampler or self._sample_system
        self._lock = threading.RLock()
        self._capacity = 1  # conservative until the first real measurement
        self._reason = "telemetry_unavailable"
        self._sample = None
        self._sample_at = None
        self._recover_since = None
        self._recover_target = None
        self._active = set()
        self._human_owners = set()
        self._stop = threading.Event()
        self._thread = None

    @staticmethod
    def _sample_system():
        import psutil
        # Runs ONLY on the monitor thread. A real interval avoids the meaningless
        # first non-blocking cpu_percent reading and per-thread baseline issues.
        cpu = psutil.cpu_percent(interval=0.2)
        memory = psutil.virtual_memory()
        return ResourceSample(cpu, memory.percent, memory.available)

    def observe(self, sample: ResourceSample | None):
        with self._lock:
            previous = (self._capacity, self._reason)
            if sample is not None and not (
                math.isfinite(sample.cpu_percent) and 0 <= sample.cpu_percent <= 100
                and math.isfinite(sample.memory_percent) and 0 <= sample.memory_percent <= 100
                and math.isfinite(sample.available_bytes) and sample.available_bytes >= 0
            ):
                sample = None
            if sample is None:
                self._capacity = min(1, self._capacity)
                self._reason = "telemetry_unavailable"
                self._recover_since = self._recover_target = None
                self._sample_at = None
            else:
                first = self._sample is None
                self._sample, self._sample_at = sample, self._clock()
                cpu, ram, available = sample.cpu_percent, sample.memory_percent, sample.available_bytes / GIB
                if ram >= 88 or available <= 1:
                    target, reason = 0, "memory_pressure"
                elif cpu >= 85:
                    target, reason = 0, "cpu_pressure"
                elif cpu >= 70 or ram >= 80 or available <= 2:
                    target, reason = 1, "reduced_capacity"
                else:
                    target, reason = 2, "normal"
                # Lower recovery thresholds avoid on/off cycling near a limit.
                if self._capacity == 0 and target > 0 and (cpu >= 75 or ram >= 83 or available <= 1.5):
                    target = 0
                    reason = self._reason if self._reason != "normal" else "recovery_wait"
                elif self._capacity <= 1 and target == 2 and (cpu >= 65 or ram >= 75 or available <= 2.5):
                    target, reason = 1, "reduced_capacity"
                if first or target <= self._capacity:
                    self._capacity, self._reason = target, reason
                    self._recover_since = self._recover_target = None
                else:
                    if self._recover_target != target:
                        self._recover_target, self._recover_since = target, self._clock()
                    if self._clock() - self._recover_since >= self.recovery_seconds:
                        self._capacity, self._reason = target, reason
                        self._recover_since = self._recover_target = None
            if previous != (self._capacity, self._reason):
                log.info("[CYRA Resources] background_limit=%s reason=%s", self._capacity, self._reason)

    def snapshot(self):
        with self._lock:
            if self._sample_at is not None and self._clock() - self._sample_at > self.stale_seconds:
                self.observe(None)
            return {"capacity": 0 if self._human_owners else self._capacity,
                    "resource_capacity": self._capacity, "active": len(self._active),
                    "reason": "human_attention" if self._human_owners else self._reason,
                    "sample": asdict(self._sample) if self._sample is not None else None,
                    "telemetry_available": self._sample_at is not None}

    def set_human_active(self, owner: str, active: bool):
        with self._lock:
            if active:
                self._human_owners.add(owner)
            else:
                self._human_owners.discard(owner)

    def try_acquire(self):
        with self._lock:
            if len(self._active) >= self.snapshot()["capacity"]:
                return None
            token = object()
            self._active.add(token)
            return token

    def release(self, token):
        with self._lock:
            self._active.discard(token)

    def should_yield(self):
        state = self.snapshot()
        return state["capacity"] == 0 or state["active"] > state["capacity"]

    @contextmanager
    def slot(self):
        token = self.try_acquire()
        try:
            yield token is not None
        finally:
            if token is not None:
                self.release(token)

    def start(self):
        with self._lock:
            if self._thread is not None:
                return
            def monitor():
                while not self._stop.is_set():
                    try:
                        self.observe(self._sampler())
                    except Exception:
                        self.observe(None)
                    self._stop.wait(self.poll_seconds)
            self._thread = threading.Thread(target=monitor, name="cyra-resource-monitor", daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1)


_instance = None
_instance_lock = threading.Lock()


def get_resource_governor():
    global _instance
    with _instance_lock:
        if _instance is None:
            _instance = ResourceGovernor()
            _instance.start()
            print("[CYRA Resources] Control activo: hasta 2 trabajos de fondo; "
                  "pausa de nuevos pasos con CPU >=85%, RAM >=88% o disponible <=1 GiB.")
        return _instance
