# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Zero-setup per-request background tasks executed after HTTP response delivery."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable
from dataclasses import dataclass

logger = logging.getLogger("aether.http.background")


@dataclass(frozen=True, slots=True)
class _BackgroundTask:
    func: Callable[..., object]
    args: tuple[object, ...]
    kwargs: dict[str, object]


class BackgroundTasks:
    """Collect sync or async tasks to execute after sending the HTTP response."""

    def __init__(self) -> None:
        """Create an empty per-request background task queue."""
        self._tasks: list[_BackgroundTask] = []

    def add_task(
        self,
        func: Callable[..., object],
        *args: object,
        **kwargs: object,
    ) -> None:
        """Schedule ``func(*args, **kwargs)`` to run after the response is sent."""
        self._tasks.append(_BackgroundTask(func=func, args=args, kwargs=dict(kwargs)))

    @property
    def count(self) -> int:
        """Return the number of queued tasks."""
        return len(self._tasks)

    async def run_all(self) -> None:
        """Execute all queued tasks in FIFO order, logging any task errors."""
        for task in self._tasks:
            try:
                outcome = task.func(*task.args, **task.kwargs)
                if inspect.isawaitable(outcome):
                    await outcome
            except Exception:
                logger.exception("Unhandled exception in background task %r", task.func)


__all__ = ["BackgroundTasks"]
