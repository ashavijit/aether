# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Lifecycle-managed async interval and background task scheduler."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TypeVar, cast

from aether_core import DynamicModule, Module
from aether_di import Provider

HandlerT = TypeVar("HandlerT", bound=Callable[..., object])

_INTERVAL_ATTR = "__aether_interval_seconds__"
_CRON_ATTR = "__aether_cron_expr__"

type JobCallable = Callable[[], Awaitable[None] | None]


def Interval(seconds: float) -> Callable[[HandlerT], HandlerT]:
    """Schedule a method or function to run periodically every ``seconds``."""
    if seconds <= 0:
        raise ValueError("Interval seconds must be positive")

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _INTERVAL_ATTR, seconds)
        return handler

    return decorate


def Cron(expression: str) -> Callable[[HandlerT], HandlerT]:
    """Schedule a method or function using a 5-field cron expression."""
    _parse_cron(expression)

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _CRON_ATTR, expression)
        return handler

    return decorate


@dataclass(frozen=True, slots=True)
class ScheduledJob:
    """Registered periodic or cron job definition."""

    name: str
    callback: JobCallable
    interval_seconds: float | None = None
    cron_expression: str | None = None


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

    def add_cron(
        self,
        name: str,
        expression: str,
        callback: JobCallable,
    ) -> None:
        """Register a 5-field cron job and start it if active."""
        _parse_cron(expression)
        job = ScheduledJob(
            name=name,
            cron_expression=expression,
            callback=callback,
        )
        self._jobs[name] = job
        if self._running:
            self._start_job(job)

    def register_handlers(self, instance: object) -> None:
        """Register all ``@Interval`` and ``@Cron`` methods on ``instance``."""
        prefix = type(instance).__qualname__
        for attr_name in dir(instance):
            if attr_name.startswith("_"):
                continue
            member = getattr(instance, attr_name, None)
            if not callable(member):
                continue
            seconds = getattr(member, _INTERVAL_ATTR, None)
            if isinstance(seconds, (int, float)):
                self.add_interval(
                    f"{prefix}.{attr_name}", float(seconds), cast(JobCallable, member)
                )
                continue
            cron_expr = getattr(member, _CRON_ATTR, None)
            if isinstance(cron_expr, str):
                self.add_cron(
                    f"{prefix}.{attr_name}", cron_expr, cast(JobCallable, member)
                )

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
                if job.interval_seconds is not None:
                    delay = job.interval_seconds
                elif job.cron_expression is not None:
                    delay = next_cron_delay(job.cron_expression)
                else:
                    break
                await asyncio.sleep(delay)
                if not self._running:
                    break
                result = job.callback()
                if inspect.isawaitable(result):
                    await result

        self._tasks[job.name] = asyncio.create_task(runner())


def next_cron_delay(expression: str, *, now: datetime | None = None) -> float:
    """Compute seconds until the next UTC minute matching ``expression``."""
    minutes, hours, doms, months, dows = _parse_cron(expression)
    current = (now or datetime.now(UTC)).replace(second=0, microsecond=0) + timedelta(
        minutes=1
    )
    for _ in range(366 * 24 * 60):
        cron_dow = (current.weekday() + 1) % 7
        if (
            current.minute in minutes
            and current.hour in hours
            and current.day in doms
            and current.month in months
            and cron_dow in dows
        ):
            baseline = now or datetime.now(UTC)
            return max(0.0, (current - baseline).total_seconds())
        current += timedelta(minutes=1)
    raise ValueError(f"Cron expression never matches within one year: {expression!r}")


def _parse_cron(
    expression: str,
) -> tuple[set[int], set[int], set[int], set[int], set[int]]:
    parts = expression.strip().split()
    if len(parts) != 5:
        raise ValueError("Cron expression must have exactly 5 fields")
    ranges = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 6))
    parsed = tuple(
        _parse_cron_field(field, low, high)
        for field, (low, high) in zip(parts, ranges, strict=True)
    )
    return parsed[0], parsed[1], parsed[2], parsed[3], parsed[4]


def _parse_cron_field(field: str, low: int, high: int) -> set[int]:
    values: set[int] = set()
    for part in field.split(","):
        if "/" in part:
            base, step_str = part.split("/", 1)
            step = int(step_str)
            if step <= 0:
                raise ValueError(f"Invalid cron step in {field!r}")
        else:
            base, step = part, 1
        if base == "*":
            start, end = low, high
        elif "-" in base:
            a, b = base.split("-", 1)
            start, end = int(a), int(b)
        else:
            start = end = int(base)
        if start < low or end > high or start > end:
            raise ValueError(f"Cron value out of range in {field!r}")
        values.update(range(start, end + 1, step))
    return values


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


__all__ = [
    "Cron",
    "Interval",
    "ScheduleModule",
    "ScheduledJob",
    "SchedulerService",
    "next_cron_delay",
]
