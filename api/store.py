"""
In-memory task store for the v0.2 API.

Each /review call creates a TaskState identified by a UUID. The
ParallelOrchestrator runs in the background and pushes events into
the task's asyncio.Queue; the SSE handler drains that queue.

A `None` sentinel pushed onto the queue tells the SSE handler that
the producer is finished. State is process-local — restarting the
server clears everything (per CLAUDE.md: v0.2 不持久化).
"""
from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Optional, Union

from api.models import CompleteEvent, ProgressEvent

QueueEvent = Union[ProgressEvent, CompleteEvent, None]


@dataclass
class TaskState:
    task_id: str
    queue: "asyncio.Queue[QueueEvent]"
    finished: bool = False
    final: Optional[CompleteEvent] = None
    progress_history: list[ProgressEvent] = field(default_factory=list)


class TaskStore:
    """Process-local task registry. Not thread-safe across event loops."""

    def __init__(self) -> None:
        self._tasks: dict[str, TaskState] = {}

    def create(self) -> TaskState:
        task_id = str(uuid.uuid4())
        state = TaskState(task_id=task_id, queue=asyncio.Queue())
        self._tasks[task_id] = state
        return state

    def get(self, task_id: str) -> Optional[TaskState]:
        return self._tasks.get(task_id)

    def clear(self) -> None:
        """Drop all tasks. Used by tests to isolate runs."""
        self._tasks.clear()


_default_store = TaskStore()


def get_store() -> TaskStore:
    """FastAPI dependency: returns the process-wide TaskStore singleton.

    Tests override via ``app.dependency_overrides[get_store]`` if they
    want isolation, but the default singleton is fine for the smoke path.
    """
    return _default_store
