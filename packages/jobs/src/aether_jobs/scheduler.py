# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Lifecycle-managed async interval and background task scheduler."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

from aether_core import DynamicModule, Module
from aether_di import Provider

HandlerT = TypeVar("HandlerT", bound=Callable[..., object])

_INTERVAL_ATTR = "__aether_interval_seconds__"

type JobCallable = Callable[[], Awaitable[None] | None]


def Interval(seconds: float) -> Callable[[HandlerT], HandlerT]:
    """Schedule a method or function to run periodically every ``seconds``."""
    if seconds <= 0:
        raise ValueError("Interval seconds must be positive")

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _INTERVAL_ATTR, seconds)
        return handler

    return decorate


@dataclass(frozen=True, slots=True)
class ScheduledJob:
    """Registered periodic job definition."""

    name: str
    interval_seconds: float
    callback: JobCallable


class SchedulerService:
    """Run periodic async jobs and cancel them deterministically on shutdown."""

    def __init__(self) -> None:
        """Initialize an empty job registry."""
        self._jobs: dict[str, ScheduledJob] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._running = False

    def add_interval(
        self,
        name: str,
        interval_seconds: float,
        callback: JobCallable,
    ) -> None:
        """Register a periodic job and start it if the scheduler is active."""
        if interval_seconds <= 0:
            raise ValueError("Interval seconds must be positive")
        job = ScheduledJob(
            name=name,
            interval_seconds=interval_seconds,
            callback=callback,
        )
        self._jobs[name] = job
        if self._running:
            self._start_job(job)

    def register_handlers(self, instance: object) -> None:
        """Register all ``@Interval`` methods declared on ``instance``."""
        prefix = type(instance).__qualname__
        for attr_name in dir(instance):
            if attr_name.startswith("_"):
                continue
            member = getattr(instance, attr_name, None)
            if not callable(member):
                continue
            seconds = getattr(member, _INTERVAL_ATTR, None)
            if isinstance(seconds, (int, float)):
                self.add_interval(f"{prefix}.{attr_name}", float(seconds), member)

    async def on_application_bootstrap(self) -> None:
        """Start all registered interval tasks after modules initialize."""
        self._running = True
        for job in self._jobs.values():
            self._start_job(job)

    async def on_application_shutdown(self) -> None:
        """Cancel and await all running interval tasks during shutdown."""
        self._running = False
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _start_job(self, job: ScheduledJob) -> None:
        if job.name in self._tasks:
            return

        async def runner() -> None:
            while self._running:
                await asyncio.sleep(job.interval_seconds)
                if not self._running:
                    break
                result = job.callback()
                if inspect.isawaitable(result):
                    await result

        self._tasks[job.name] = asyncio.create_task(runner())


@Module(
    providers=[SchedulerService],
    exports=[SchedulerService],
    global_module=True,
)
class ScheduleModule:
    """Provide ``SchedulerService`` globally or via ``for_root``."""

    @classmethod
    def for_root(
        cls,
        *,
        jobs: Sequence[type] = (),
        global_module: bool = True,
    ) -> DynamicModule:
        """Configure ``ScheduleModule`` dynamically with auto-registered jobs."""
        providers: list[object] = list(jobs)
        if jobs:

            def _make_registrar(
                scheduler: SchedulerService,
                *instances: object,
            ) -> object:
                for instance in instances:
                    scheduler.register_handlers(instance)
                return object()

            providers.append(
                Provider(
                    provide=object(),
                    use_factory=_make_registrar,
                    inject=(SchedulerService, *jobs),
                )
            )
        return DynamicModule(
            module=cls,
            providers=tuple(providers),
            exports=tuple(jobs),
            global_module=global_module,
        )


__all__ = ["Interval", "ScheduleModule", "ScheduledJob", "SchedulerService"]
