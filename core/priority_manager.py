"""Cooperative priorities: a requested pause is not an actual stopped operation."""
from __future__ import annotations

from enum import IntEnum


class Priority(IntEnum):
    HUMAN = 0
    CRITICAL = 1
    NORMAL = 2
    BACKGROUND = 3


class PriorityManager:
    @staticmethod
    def classify(*, human: bool = False, critical: bool = False,
                 background: bool = False) -> Priority:
        if human:
            return Priority.HUMAN
        if critical:
            return Priority.CRITICAL
        return Priority.BACKGROUND if background else Priority.NORMAL

    @staticmethod
    def human_pending(tasks) -> bool:
        return any(t.priority == Priority.HUMAN and t.state in
                   {"QUEUED", "RUNNING", "PAUSED"} for t in tasks)

    @staticmethod
    def critical_running(tasks) -> bool:
        return any(t.state == "RUNNING" and t.critical for t in tasks)
