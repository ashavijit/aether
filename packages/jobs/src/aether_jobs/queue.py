# Copyright (c) 2026 Aether contributors.
# Version: 0.1.1
"""Nest/BullMQ-style async job queues with pluggable backends and concurrency."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from aether_core import (
    DynamicModule,
    Module,
    OnApplicationBootstrap,
    OnApplicationShutdown,
)
from aether_di import Injectable, Provider

from aether_jobs.backends import InMemoryQueueBackend, QueueBackend

_PROCESSOR_ATTR = "__aether_queue_processor__"
_PROCESS_ATTR = "__aether_queue_process__"


class JobStatus(StrEnum):
    """Lifecycle status of a queued background job."""

    WAITING = "waiting"
    ACTIVE = "active"
    COMPLETED = "completed"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"


@dataclass(slots=True)
class Job:
    """Queued work item with payload, retry counter, and outcome."""

    id: str
    queue: str
    name: str
    payload: object = None
    attempts: int = 0
    max_attempts: int = 3
    status: JobStatus = JobStatus.WAITING
    error: str | None = None
    result: object = None


def Processor[T: type](queue_name: str) -> Callable[[T], T]:
    """Declare a class as a queue worker handling jobs from ``queue_name``."""
    if not queue_name.strip():
        raise ValueError("Processor queue_name must not be empty")

    def decorate(cls: T) -> T:
        setattr(cls, _PROCESSOR_ATTR, queue_name.strip())
        return cls

    return decorate


def Process[F: Callable[..., object]](job_name: str = "*") -> Callable[[F], F]:
    """Mark a processor method as the handler for ``job_name`` (or ``'*'``)."""

    def decorate(func: F) -> F:
        setattr(func, _PROCESS_ATTR, job_name)
        return func

    return decorate


@Injectable()
class QueueService(OnApplicationBootstrap, OnApplicationShutdown):
    """Async job queue supporting pluggable backends, retries, and concurrency."""

    def __init__(
        self,
        *,
        retry_delay: float = 0.01,
        backend: QueueBackend | None = None,
        concurrency: int = 1,
    ) -> None:
        """Initialize queue service with optional ``backend`` and ``concurrency``."""
        if concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        self.retry_delay = retry_delay
        self.concurrency = concurrency
        self._backend: QueueBackend = (
            backend if backend is not None else InMemoryQueueBackend()
        )
        self._dead_letter_cache: dict[str, list[Job]] = {}
        self._handlers: dict[tuple[str, str], Callable[[Job], object]] = {}
        self._workers: list[asyncio.Task[None]] = []
        self._wakeup: dict[str, asyncio.Event] = {}
        self._running = False

    @property
    def backend(self) -> QueueBackend:
        """Return the configured ``QueueBackend`` instance."""
        return self._backend

    def register_processor(self, instance: object) -> None:
        """Discover ``@Process`` methods on a ``@Processor`` instance."""
        queue_name = getattr(type(instance), _PROCESSOR_ATTR, None)
        if not isinstance(queue_name, str) or not queue_name:
            raise ValueError(
                f"Processor {type(instance).__qualname__} requires @Processor(queue)"
            )
        for name, _ in inspect.getmembers(type(instance), predicate=inspect.isfunction):
            bound = getattr(instance, name)
            job_name = getattr(bound, _PROCESS_ATTR, None)
            if isinstance(job_name, str):
                self._handlers[(queue_name, job_name)] = bound

    async def enqueue(
        self,
        queue: str,
        name: str,
        payload: object = None,
        *,
        max_attempts: int = 3,
    ) -> Job:
        """Push a new job onto ``queue`` and wake up active worker tasks."""
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        job = Job(
            id=uuid.uuid4().hex,
            queue=queue,
            name=name,
            payload=payload,
            max_attempts=max_attempts,
        )
        await self._backend.push(queue, job)
        event = self._wakeup.get(queue)
        if event is not None:
            event.set()
        return job

    async def process_next(self, queue: str) -> Job | None:
        """Pop and execute the next job in ``queue``, retrying or dead-lettering."""
        job = await self._backend.pop(queue)
        if job is None:
            return None
        handler = self._handlers.get((queue, job.name)) or self._handlers.get(
            (queue, "*")
        )
        if handler is None:
            job.status = JobStatus.DEAD_LETTER
            job.error = f"No handler registered for {queue}:{job.name}"
            await self._record_dead_letter(queue, job)
            return job
        job.status = JobStatus.ACTIVE
        job.attempts += 1
        try:
            outcome = handler(job)
            if inspect.isawaitable(outcome):
                outcome = await outcome
            job.result = outcome
            job.status = JobStatus.COMPLETED
            job.error = None
        except Exception as error:
            job.error = str(error)
            if job.attempts < job.max_attempts:
                job.status = JobStatus.FAILED
                await asyncio.sleep(self.retry_delay)
                await self._backend.push(queue, job)
                event = self._wakeup.get(queue)
                if event is not None:
                    event.set()
            else:
                job.status = JobStatus.DEAD_LETTER
                await self._record_dead_letter(queue, job)
        return job

    async def drain(self, queue: str) -> list[Job]:
        """Process all currently queued jobs (including retries) in ``queue``."""
        processed: list[Job] = []
        while await self._backend.size(queue) > 0:
            job = await self.process_next(queue)
            if job is not None:
                processed.append(job)
        return processed

    def dead_letters(self, queue: str) -> list[Job]:
        """Return dead-lettered jobs recorded for ``queue`` (sync helper)."""
        sync_fn = getattr(self._backend, "dead_letters_sync", None)
        if callable(sync_fn):
            result = sync_fn(queue)
            if isinstance(result, list):
                return list(result)
        return list(self._dead_letter_cache.get(queue, ()))

    async def dead_letters_async(self, queue: str) -> list[Job]:
        """Return dead-lettered jobs from the configured backend asynchronously."""
        return await self._backend.dead_letters(queue)

    async def on_application_bootstrap(self) -> None:
        """Start ``concurrency`` worker tasks for each registered queue."""
        self._running = True
        queues = {queue for queue, _ in self._handlers}
        for queue in queues:
            event = asyncio.Event()
            self._wakeup[queue] = event
            for _ in range(self.concurrency):
                self._workers.append(
                    asyncio.create_task(self._worker_loop(queue, event))
                )

    async def on_application_shutdown(self) -> None:
        """Stop all background queue worker tasks and close backend resources."""
        self._running = False
        for event in self._wakeup.values():
            event.set()
        for task in self._workers:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._workers.clear()
        await self._backend.close()

    async def _record_dead_letter(self, queue: str, job: Job) -> None:
        self._dead_letter_cache.setdefault(queue, []).append(job)
        await self._backend.add_dead_letter(queue, job)

    async def _worker_loop(self, queue: str, event: asyncio.Event) -> None:
        while self._running:
            while await self._backend.size(queue) > 0 and self._running:
                await self.process_next(queue)
            event.clear()
            if await self._backend.size(queue) == 0 and self._running:
                await event.wait()


@Module()
class QueueModule:
    """Module exposing ``QueueService`` and registering ``@Processor`` workers."""

    @classmethod
    def for_root(
        cls,
        *,
        processors: Sequence[type] = (),
        retry_delay: float = 0.01,
        backend: QueueBackend | None = None,
        concurrency: int = 1,
    ) -> DynamicModule:
        """Configure ``QueueService`` with optional ``backend`` and ``concurrency``."""
        processor_types = tuple(processors)

        def create_queue_service(*instances: object) -> QueueService:
            service = QueueService(
                retry_delay=retry_delay,
                backend=backend,
                concurrency=concurrency,
            )
            for instance in instances:
                service.register_processor(instance)
            return service

        return DynamicModule(
            module=cls,
            providers=(
                *processor_types,
                Provider(
                    provide=QueueService,
                    use_factory=create_queue_service,
                    inject=processor_types,
                ),
            ),
            exports=(QueueService,),
        )


__all__ = [
    "Job",
    "JobStatus",
    "Process",
    "Processor",
    "QueueModule",
    "QueueService",
]
