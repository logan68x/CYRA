"""Persistent, bounded, cooperative task scheduler.

Handlers execute ONE safe step and return a checkpoint. No thread is forcibly
killed. A blocking API call finishes before that task can really be paused.
Handlers must be idempotent at checkpoints; unsafe interrupted work waits for
manual review instead of replaying side effects after a crash.
"""
from __future__ import annotations

import copy
import json
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from queue import Empty, PriorityQueue
from typing import Callable

from core.priority_manager import Priority, PriorityManager
from memory.operational_memory import OperationalMemory


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Task:
    id: str
    name: str
    kind: str
    priority: int = 2
    description: str = ""
    state: str = "QUEUED"
    resumable: bool = True
    checkpoint: dict | None = None
    source: str = "desktop"
    created_at: str = field(default_factory=now)
    updated_at: str = field(default_factory=now)
    metadata: dict = field(default_factory=dict)
    critical: bool = False
    pause_requested: bool = False
    cancel_requested: bool = False
    failure_reason: str | None = None
    retry_count: int = 0
    checkpoint_version: int = 1


@dataclass
class StepResult:
    checkpoint: dict = field(default_factory=dict)
    completed: bool = False


class TaskQueue:
    def __init__(self, store: OperationalMemory, max_heavy_tasks: int = 2, *, resources=None):
        if max_heavy_tasks < 1:
            raise ValueError("max_heavy_tasks must be positive")
        self.store = store
        self.max_heavy_tasks = max_heavy_tasks
        self.resources = resources
        self._resource_owner = "queue-" + str(uuid.uuid4())
        self._resource_tokens = {}
        self._condition = threading.Condition(threading.RLock())
        self._ready = PriorityQueue()
        self._sequence = 0
        self._tasks: dict[str, Task] = {}
        self._handlers: dict[str, Callable[[Task], StepResult]] = {}
        self._stopping = False
        self._workers: list[threading.Thread] = []
        for data in store.load():
            task = Task(**data)
            if task.kind == "human_attention" and task.state in {"QUEUED", "RUNNING", "PAUSED", "WAITING"}:
                task.state = "CANCELLED"
                task.failure_reason = "La sesión humana anterior terminó; no se reproduce tras reiniciar."
                task.updated_at = now()
                store.save(asdict(task))
            elif task.state == "RUNNING":
                safe = (task.resumable and task.checkpoint is not None
                        and not task.critical and not task.cancel_requested)
                task.state = "PAUSED" if safe else "WAITING"
                task.failure_reason = "Ejecución interrumpida; checkpoint recuperado." if safe else "Requiere revisión: ejecución interrumpida sin checkpoint seguro."
                if task.cancel_requested:
                    task.failure_reason = "Cancelación pendiente al interrumpirse: revisar efectos antes de reintentar."
                task.pause_requested = False
                task.updated_at = now()
                store.save(asdict(task))
            self._tasks[task.id] = task

    def _persist(self, task: Task) -> None:
        task.updated_at = now()
        self.store.save(asdict(task))

    def _push(self, task: Task) -> None:
        self._sequence += 1
        self._ready.put((task.priority, self._sequence, task.id))

    def _sync_resource_attention(self):
        if self.resources is not None:
            self.resources.set_human_active(
                self._resource_owner, PriorityManager.human_pending(self._tasks.values()))

    def register(self, kind: str, handler: Callable[[Task], StepResult]) -> None:
        with self._condition:
            if kind == "human_attention":
                raise ValueError("Reserved external-lifecycle task kind")
            if kind in self._handlers:
                raise ValueError(f"Handler already registered: {kind}")
            self._handlers[kind] = handler
            for task in self._tasks.values():
                if task.kind != kind or task.state not in {"QUEUED", "PAUSED"}:
                    continue
                if task.checkpoint_version != 1:
                    task.state = "WAITING"
                    task.failure_reason = "Versión de checkpoint no compatible."
                else:
                    task.state = "QUEUED"
                    self._push(task)
                self._persist(task)
            self._condition.notify_all()

    def start(self) -> None:
        with self._condition:
            if self._workers:
                return
            if self._stopping:
                raise RuntimeError("Queue has been stopped")
            # One slot reserved for human interaction, beyond the heavy limit.
            for index in range(self.max_heavy_tasks + 1):
                worker = threading.Thread(target=self._work, name=f"cyra-task-{index}", daemon=True)
                self._workers.append(worker)
                worker.start()

    def submit(self, name: str, kind: str, *, priority: int = Priority.NORMAL,
               description: str = "", metadata: dict | None = None,
               resumable: bool = True, critical: bool = False, source: str = "desktop") -> str:
        priority = int(Priority(priority))
        with self._condition:
            if self._stopping:
                raise RuntimeError("Queue has been stopped")
            if kind not in self._handlers:
                raise ValueError(f"Unknown task kind: {kind}")
            task = Task(id=str(uuid.uuid4()), name=name, kind=kind, priority=priority,
                        description=description, metadata=copy.deepcopy(metadata or {}),
                        resumable=resumable, critical=critical, source=source)
            self._persist(task)
            self._tasks[task.id] = task
            self._push(task)
            if priority == Priority.HUMAN:
                for current in self._tasks.values():
                    if current.state == "RUNNING" and current.priority >= Priority.NORMAL:
                        current.pause_requested = True
                        self._persist(current)
            self._sync_resource_attention()
            self._condition.notify_all()
            return task.id

    def _take(self) -> Task | None:
        self._promote_attention()
        self._sync_resource_attention()
        human = PriorityManager.human_pending(self._tasks.values())
        critical = PriorityManager.critical_running(self._tasks.values())
        heavy = sum(t.state == "RUNNING" and t.priority != 0 for t in self._tasks.values())
        deferred = []
        selected = None
        while True:
            try:
                item = self._ready.get_nowait()
            except Empty:
                break
            task = self._tasks[item[2]]
            if task.state != "QUEUED":
                continue
            if ((task.priority == 0 and critical) or
                (task.priority != 0 and (human or heavy >= self.max_heavy_tasks))):
                deferred.append(item)
                continue
            if task.priority != 0 and self.resources is not None:
                token = self.resources.try_acquire()
                if token is None:
                    deferred.append(item)
                    continue
                self._resource_tokens[task.id] = token
            selected = task
            break
        for item in deferred:
            self._ready.put(item)
        return selected

    def _promote_attention(self) -> None:
        if PriorityManager.critical_running(self._tasks.values()):
            return
        for task in self._tasks.values():
            if task.kind == "human_attention" and task.state == "QUEUED":
                task.state = "RUNNING"
                self._persist(task)

    def begin_attention(self, source: str) -> str:
        """Register actual human work executed by its existing UI/Live thread.

        No worker is occupied merely waiting for a model turn to finish.
        No prompt, transcript or user identity is stored here.
        """
        if source not in {"desktop_text", "desktop_voice", "telegram"}:
            raise ValueError("Unsupported attention source")
        with self._condition:
            if self._stopping:
                raise RuntimeError("Queue has been stopped")
            task = Task(id=str(uuid.uuid4()), name="Atención humana", kind="human_attention",
                        priority=0, resumable=False, source=source)
            self._persist(task)
            self._tasks[task.id] = task
            for current in self._tasks.values():
                if current.state == "RUNNING" and current.priority >= Priority.NORMAL:
                    current.pause_requested = True
                    self._persist(current)
            self._promote_attention()
            self._sync_resource_attention()
            self._condition.notify_all()
            return task.id

    def attention_ready(self, task_id: str) -> bool:
        with self._condition:
            self._promote_attention()
            task = self._tasks[task_id]
            return task.kind == "human_attention" and task.state == "RUNNING"

    def end_attention(self, task_id: str, outcome: str = "COMPLETED") -> None:
        if outcome not in {"COMPLETED", "CANCELLED", "FAILED"}:
            raise ValueError("Invalid attention outcome")
        with self._condition:
            task = self._tasks[task_id]
            if task.kind != "human_attention":
                raise ValueError("Not an attention task")
            if task.state in {"COMPLETED", "CANCELLED", "FAILED"}:
                return
            task.state = outcome
            self._persist(task)
            self._sync_resource_attention()
            if not PriorityManager.human_pending(self._tasks.values()):
                for current in self._tasks.values():
                    if current.pause_requested:
                        current.pause_requested = False
                        self._persist(current)
            self._condition.notify_all()

    def _resume(self) -> None:
        if PriorityManager.human_pending(self._tasks.values()):
            return
        if self.resources is not None:
            state = self.resources.snapshot()
            if state["active"] >= state["capacity"]:
                return
        for task in self._tasks.values():
            if task.state == "PAUSED" and task.kind in self._handlers:
                task.state = "QUEUED"
                task.pause_requested = False
                self._persist(task)
                self._push(task)

    def _work(self) -> None:
        while True:
            with self._condition:
                task = None
                while not self._stopping:
                    self._resume()
                    task = self._take()
                    if task:
                        break
                    # Resource recovery is external to queue events; periodically
                    # retry admission without a busy loop or user resubmission.
                    self._condition.wait(timeout=1.0 if self.resources is not None else None)
                if self._stopping:
                    return
                task.state = "RUNNING"
                try:
                    self._persist(task)
                except BaseException:
                    if self.resources is not None:
                        self.resources.release(self._resource_tokens.pop(task.id, None))
                    raise
                snapshot = copy.deepcopy(task)
            try:
                result = self._handlers[task.kind](snapshot)
                if not isinstance(result, StepResult):
                    raise TypeError("Task handler must return StepResult")
                checkpoint = json.loads(json.dumps(result.checkpoint, allow_nan=False))
                if not isinstance(checkpoint, dict):
                    raise TypeError("Checkpoint must be a JSON object")
                with self._condition:
                    task.checkpoint = checkpoint
                    task.failure_reason = None
                    if task.cancel_requested:
                        task.state = "CANCELLED"
                    elif result.completed:
                        task.state = "COMPLETED"
                    elif task.priority != 0 and (PriorityManager.human_pending(self._tasks.values())
                            or (self.resources is not None and self.resources.should_yield())):
                        task.state = "PAUSED"
                    else:
                        task.state = "QUEUED"
                    task.pause_requested = False
                    self._persist(task)
                    if task.state == "QUEUED":
                        self._push(task)
                    self._sync_resource_attention()
                    self._condition.notify_all()
            except Exception as exc:
                with self._condition:
                    task.state = "FAILED"
                    task.failure_reason = str(exc)[:2000]
                    task.pause_requested = False
                    self._persist(task)
                    self._sync_resource_attention()
                    self._condition.notify_all()
            finally:
                with self._condition:
                    if self.resources is not None:
                        self.resources.release(self._resource_tokens.pop(task.id, None))
                    self._condition.notify_all()

    def get(self, task_id: str) -> Task:
        with self._condition:
            return copy.deepcopy(self._tasks[task_id])

    def cancel(self, task_id: str) -> None:
        with self._condition:
            task = self._tasks[task_id]
            if task.kind == "human_attention":
                self.end_attention(task_id, "CANCELLED")
                return
            if task.state in {"COMPLETED", "FAILED", "CANCELLED"}:
                return
            if task.state == "RUNNING":
                task.cancel_requested = True
            else:
                task.state = "CANCELLED"
            self._persist(task)
            self._sync_resource_attention()
            self._condition.notify_all()

    def retry(self, task_id: str) -> None:
        """Explicit retry; never automatically replay failed/unsafe work."""
        with self._condition:
            task = self._tasks[task_id]
            if task.state not in {"FAILED", "WAITING"} or task.kind not in self._handlers:
                raise ValueError("Task is not retryable")
            if task.checkpoint_version != 1:
                raise ValueError("Unsupported checkpoint version")
            task.state, task.failure_reason = "QUEUED", None
            task.retry_count += 1
            task.cancel_requested = False
            self._persist(task)
            self._push(task)
            self._sync_resource_attention()
            self._condition.notify_all()

    def public_status(self) -> list[dict]:
        with self._condition:
            # Intentionally exclude goal, metadata, checkpoints and errors.
            return [{"id": t.id, "kind": t.kind, "priority": t.priority,
                     "state": t.state, "pause_requested": t.pause_requested,
                     "retry_count": t.retry_count, "updated_at": t.updated_at}
                    for t in self._tasks.values()]

    def shutdown(self, timeout: float = 5) -> bool:
        with self._condition:
            self._stopping = True
            self._condition.notify_all()
        for worker in self._workers:
            worker.join(timeout=timeout)
        return not any(worker.is_alive() for worker in self._workers)
