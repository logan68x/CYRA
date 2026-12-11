"""Bridge existing human handlers to the cooperative scheduler.

Only lifecycle metadata is persisted. A Live lease ends on response/playback
completion, cancellation or disconnect; it is never replayed after restart.
"""
from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import dataclass


@dataclass
class AttentionTicket:
    id: str
    queue: object
    last_activity: float
    deferred: bool = False
    live: bool = False
    ended: bool = False


class HumanAttention:
    def __init__(self, queue_factory=None, on_error=None, idle_timeout=120.0, clock=time.monotonic):
        self._factory = queue_factory or self._default_queue
        self._on_error = on_error or (lambda message: None)
        self._clock = clock
        self.idle_timeout = idle_timeout
        self._lock = threading.RLock()
        self._tickets = {}
        self._live = set()
        self._draining = set()
        self._voice = None
        self._tools = 0

    @staticmethod
    def _default_queue():
        from agent.task_queue import get_queue
        return get_queue().scheduler

    def begin(self, source):
        with self._lock:
            # Stop/disconnect must not observe the persisted task before its
            # corresponding local ticket is registered.
            queue = self._factory()
            ticket = AttentionTicket(queue.begin_attention(source), queue, self._clock())
            try:
                queue.start()
            except Exception:
                queue.end_attention(ticket.id, "FAILED")
                raise
            self._tickets[ticket.id] = ticket
            return ticket

    def end(self, ticket, outcome="COMPLETED"):
        with self._lock:
            if ticket is None or ticket.ended:
                return
            ticket.queue.end_attention(ticket.id, outcome)
            ticket.ended = True
            self._tickets.pop(ticket.id, None)
            self._live.discard(ticket.id)
            self._draining.discard(ticket.id)
            if self._voice == ticket.id:
                self._voice = None

    def _ready(self, ticket):
        if ticket.ended:
            return False
        state = ticket.queue.get(ticket.id).state
        if state in {"COMPLETED", "FAILED", "CANCELLED"}:
            self.end(ticket, state)
            return False
        return ticket.queue.attention_ready(ticket.id)

    async def wait_ready(self, ticket):
        deadline = self._clock() + self.idle_timeout
        while not ticket.ended:
            if self._ready(ticket):
                return True
            if self._clock() >= deadline:
                self.end(ticket, "FAILED")
                raise TimeoutError("La operación crítica no alcanzó un punto seguro a tiempo.")
            await asyncio.sleep(.05)
        return False

    async def wait_live_slot(self, ticket, busy=lambda: False):
        """Serialize human text on Live's shared, untagged response stream."""
        deadline = self._clock() + self.idle_timeout
        while not ticket.ended:
            with self._lock:
                occupied = bool((self._live | self._draining) - {ticket.id})
            if not occupied and not busy():
                return True
            if self._clock() >= deadline:
                self.end(ticket, "FAILED")
                raise TimeoutError("El turno anterior de Live no terminó a tiempo.")
            await asyncio.sleep(.05)
        return False

    def live_active(self):
        with self._lock:
            return bool(self._live or self._draining)

    def run_sync(self, callback, source="desktop_text"):
        ticket = None
        try:
            ticket = self.begin(source)
            deadline = self._clock() + self.idle_timeout
            while not self._ready(ticket):
                if ticket.ended:
                    return None
                if self._clock() >= deadline:
                    raise TimeoutError("La operación crítica sigue ocupada.")
                threading.Event().wait(.05)
            return callback(ticket)
        except BaseException:
            self.end(ticket, "FAILED")
            raise
        finally:
            if ticket is not None and not ticket.deferred:
                self.end(ticket)

    def start_text(self, callback):
        """Keep disk/network work off the UI thread. Existing handler runs here."""
        def run():
            try:
                self.run_sync(callback)
            except Exception:
                self._on_error("No se pudo completar la atención del mensaje. Revise la cola operacional.")
        worker = threading.Thread(target=run, name="cyra-human-text", daemon=True)
        worker.start()
        return worker

    def schedule(self, ticket, coroutine, loop):
        ticket.deferred = True
        try:
            if ticket.ended:
                coroutine.close()
                return None
            if not loop.is_running():
                raise RuntimeError("The Live event loop is not running")
            future = asyncio.run_coroutine_threadsafe(coroutine, loop)
        except Exception:
            coroutine.close()
            self.end(ticket, "FAILED")
            raise

        def finished(result):
            try:
                result.result()
            except BaseException:
                self.end(ticket, "CANCELLED" if result.cancelled() else "FAILED")
            else:
                if not ticket.live:
                    self.end(ticket)
        future.add_done_callback(finished)
        return future

    def attach_live(self, ticket):
        with self._lock:
            if ticket.ended:
                return False
            ticket.deferred = ticket.live = True
            ticket.last_activity = self._clock()
            self._live.add(ticket.id)
            return True

    def voice_started(self):
        with self._lock:
            # A written turn and its transcription share the active Live lease.
            if self._live:
                ticket = self._tickets[next(iter(self._live))]
            else:
                ticket = self.begin("desktop_voice")
                self.attach_live(ticket)
                self._voice = ticket.id
            ticket.last_activity = self._clock()
            return ticket

    def touch_live(self):
        with self._lock:
            for key in self._live | self._draining:
                self._tickets[key].last_activity = self._clock()

    def model_complete(self, has_audio):
        with self._lock:
            tickets = [self._tickets[key] for key in self._live]
            self._live.clear()
            self._voice = None
            for ticket in tickets:
                if has_audio:
                    ticket.last_activity = self._clock()
                    self._draining.add(ticket.id)
                else:
                    self.end(ticket)

    def playback_finished(self):
        with self._lock:
            for key in list(self._draining):
                self.end(self._tickets[key])

    def end_live(self, outcome="CANCELLED"):
        with self._lock:
            for ticket in list(self._tickets.values()):
                # Local HTTP work stays P0 until its actual handler returns.
                if ticket.deferred or ticket.queue.get(ticket.id).state == "QUEUED":
                    self.end(ticket, outcome)

    def discard_live_response(self):
        """Discard an old response without cancelling the newer waiting question."""
        with self._lock:
            for key in list(self._live | self._draining):
                self.end(self._tickets[key], "CANCELLED")

    def tools_started(self):
        with self._lock:
            self._tools += 1
            self.touch_live()

    def tools_finished(self):
        with self._lock:
            self._tools = max(0, self._tools - 1)
            self.touch_live()

    def expire_live(self):
        with self._lock:
            # Don't pretend a still-running tool stopped because it is slow.
            if self._tools:
                return 0
            expired = [self._tickets[key] for key in self._live | self._draining
                       if self._clock() - self._tickets[key].last_activity >= self.idle_timeout]
            for ticket in expired:
                self.end(ticket, "FAILED")
            return len(expired)
