from __future__ import annotations

import asyncio
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable
from uuid import uuid4


@dataclass(slots=True)
class TaskRecord:
    id: str
    kind: str
    status: str = "queued"
    created_at: float = field(default_factory=time.monotonic)
    updated_at: float = field(default_factory=time.monotonic)
    result: Any = None
    error: str | None = None


class TaskQueue:
    def __init__(self) -> None:
        self._queue: queue.Queue[tuple[str, Callable[[], Awaitable[Any]]]] = queue.Queue()
        self._tasks: dict[str, TaskRecord] = {}
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()

    def submit(self, kind: str, factory: Callable[[], Awaitable[Any]]) -> str:
        task_id = uuid4().hex
        with self._lock:
            self._tasks[task_id] = TaskRecord(id=task_id, kind=kind)
        self._queue.put((task_id, factory))
        return task_id

    def get(self, task_id: str) -> TaskRecord | None:
        with self._lock:
            return self._tasks.get(task_id)

    def _worker(self) -> None:
        while True:
            task_id, factory = self._queue.get()
            with self._lock:
                record = self._tasks.get(task_id)
                if record is None:
                    continue
                record.status = "running"
                record.updated_at = time.monotonic()
            try:
                result = asyncio.run(factory())
                with self._lock:
                    record = self._tasks.get(task_id)
                    if record is not None:
                        record.status = "completed"
                        record.result = result
                        record.updated_at = time.monotonic()
            except Exception as error:  # noqa: BLE001
                with self._lock:
                    record = self._tasks.get(task_id)
                    if record is not None:
                        record.status = "failed"
                        record.error = str(error)
                        record.updated_at = time.monotonic()
