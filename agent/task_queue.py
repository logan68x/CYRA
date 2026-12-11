"""Compatibility adapter for the existing agent_task tool and persistent jobs."""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from core.priority_manager import Priority
from core.task_queue import StepResult, Task, TaskQueue as PersistentTaskQueue
from memory.memory_manager import BASE_DIR, open_operational_memory


class TaskPriority:
    LOW = Priority.BACKGROUND
    NORMAL = Priority.NORMAL
    HIGH = Priority.CRITICAL


class TaskQueue:
    def __init__(self, path: Path | None = None, report_dir: Path | None = None,
                 generate=None, output_dir: Path | None = None, resources=None):
        self._store = open_operational_memory(path)
        from core.resource_governor import get_resource_governor
        self.resources = resources if resources is not None else get_resource_governor()
        self.scheduler = PersistentTaskQueue(self._store, max_heavy_tasks=2, resources=self.resources)
        self.report_dir = report_dir or BASE_DIR / "memory" / "operational_reports"
        self._generate = generate
        self.output_dir = output_dir
        self._callbacks = {}
        self.scheduler.register("research_report", self._report_step)

    def submit(self, goal: str, priority: int = TaskPriority.NORMAL, speak=None) -> str:
        if not str(goal).strip():
            raise ValueError("La tarea necesita un objetivo.")
        # Submitting commits before any execution or optimistic announcement.
        task_id = self.scheduler.submit("Informe de investigación", "research_report",
                                        priority=priority, metadata={"goal": str(goal)})
        if speak:
            self._callbacks[task_id] = speak
        self.scheduler.start()
        return task_id

    @staticmethod
    def _write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        with temporary.open("w", encoding="utf-8") as output:
            output.write(text)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)

    def _report_step(self, task: Task) -> StepResult:
        draft = self.report_dir / f"{task.id}.md"
        if not (task.checkpoint or {}).get("draft_ready"):
            if self._generate is None:
                from core.ai_router import route_request, _is_model_error
                result = route_request(query=(
                    "Genera un informe detallado en Markdown para esta solicitud:\n"
                    + str(task.metadata["goal"])
                ), task_type="research", max_tokens=1500, model_override=None)
                if _is_model_error(result):
                    raise RuntimeError("El proveedor no pudo completar el informe: " + str(result))
            else:
                result = self._generate(str(task.metadata["goal"]))
            if not isinstance(result, str) or not result.strip():
                raise RuntimeError("El proveedor no devolvió un informe.")
            self._write(draft, result)
            return StepResult({"draft_ready": True})

        # Replaying this step targets the same file, never duplicate reports.
        desktop = Path.home() / "Desktop"
        destination = (self.output_dir or (desktop if desktop.is_dir() else self.report_dir)) / f"Reporte_CYRA_{task.id}.md"
        self._write(destination, draft.read_text(encoding="utf-8"))
        speak = self._callbacks.pop(task.id, None)
        if speak:
            try:
                speak("Terminé el reporte. Quedó guardado en " + str(destination.parent) + ".")
            except Exception:
                logging.getLogger(__name__).warning("Reporte guardado; notificación no disponible.")
        return StepResult({"draft_ready": True, "output_path": str(destination)}, completed=True)

    def status(self) -> list[dict]:
        return self.scheduler.public_status()

    def format_status(self) -> str:
        rows = self.status()
        resources = self.resources.snapshot()
        reason = {"normal": "carga normal", "reduced_capacity": "concurrencia reducida",
                  "cpu_pressure": "CPU elevada", "memory_pressure": "memoria escasa",
                  "human_attention": "prioridad de la conversación",
                  "telemetry_unavailable": "medición no disponible"}.get(resources["reason"], "esperando recuperación")
        resource_status = (f"Carga: {resources['active']} trabajos pesados activos; "
                           f"límite actual {resources['capacity']}/2 · {reason}.")
        if not rows:
            return "No hay tareas registradas en la cola operacional.\n" + resource_status
        labels = {"QUEUED": "En espera", "RUNNING": "En ejecución", "PAUSED": "En pausa",
                  "WAITING": "Requiere revisión", "COMPLETED": "Completadas",
                  "FAILED": "Fallidas", "CANCELLED": "Canceladas"}
        lines = ["Cola operacional: informes, consejo de agentes y atención humana (no incluye todavía todas las herramientas):"]
        lines.append(resource_status)
        for state, label in labels.items():
            selected = [row for row in rows if row["state"] == state]
            if selected:
                lines.append(f"{label}: {len(selected)}")
                for row in selected[-5:]:
                    suffix = " · pausa solicitada; esperando un punto seguro" if row["pause_requested"] else ""
                    name = {"human_attention":"Atención humana","agent_council_turn":"Consejo de agentes","research_report":"Informe","user_help":"Apoyo a consulta del usuario"}.get(row["kind"],row["kind"])
                    lines.append(f"- {name} {row['id'][:8]} · P{row['priority']}{suffix}")
        return "\n".join(lines)


_instance = None
_instance_lock = threading.Lock()


def get_queue() -> TaskQueue:
    global _instance
    with _instance_lock:
        if _instance is None:
            _instance = TaskQueue()
        return _instance
