# Copyright (c) 2026 Aether contributors.
# Version: 0.1.1
"""Pluggable queue storage backends: in-memory, SQLite, and Redis."""

from __future__ import annotations

import inspect
import json
import sqlite3
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from aether_jobs.queue import Job


def _serialize_job(job: Job) -> str:
    """Serialize a ``Job`` dataclass into a JSON string."""
    return json.dumps(
        {
            "id": job.id,
            "queue": job.queue,
            "name": job.name,
            "payload": job.payload,
            "attempts": job.attempts,
            "max_attempts": job.max_attempts,
            "status": str(job.status),
            "error": job.error,
            "result": job.result,
        },
        separators=(",", ":"),
    )


def _deserialize_job(raw: str) -> Job:
    """Restore a ``Job`` instance from its JSON representation."""
    from aether_jobs.queue import Job, JobStatus

    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Serialized job must be a JSON object")
    raw_attempts = data.get("attempts", 0)
    raw_max = data.get("max_attempts", 3)
    raw_error = data.get("error")
    return Job(
        id=str(data["id"]),
        queue=str(data["queue"]),
        name=str(data["name"]),
        payload=data.get("payload"),
        attempts=int(raw_attempts) if isinstance(raw_attempts, (int, float)) else 0,
        max_attempts=int(raw_max) if isinstance(raw_max, (int, float)) else 3,
        status=JobStatus(str(data.get("status", JobStatus.WAITING))),
        error=str(raw_error) if raw_error is not None else None,
        result=data.get("result"),
    )


class QueueBackend(Protocol):
    """Async storage contract for ``QueueService``."""

    async def push(self, queue: str, job: Job) -> None:
        """Append ``job`` to the tail of ``queue``."""
        ...

    async def pop(self, queue: str) -> Job | None:
        """Remove and return the head job from ``queue``, or ``None``."""
        ...

    async def size(self, queue: str) -> int:
        """Return the number of waiting jobs currently in ``queue``."""
        ...

    async def add_dead_letter(self, queue: str, job: Job) -> None:
        """Record a permanently failed ``job`` in ``queue``'s dead-letter store."""
        ...

    async def dead_letters(self, queue: str) -> list[Job]:
        """Return all dead-lettered jobs for ``queue``."""
        ...

    async def close(self) -> None:
        """Release any underlying storage resources."""
        ...


class InMemoryQueueBackend:
    """Default zero-I/O in-memory FIFO queue backend."""

    def __init__(self) -> None:
        """Initialize empty queue and dead-letter dictionaries."""
        self._queues: dict[str, deque[Job]] = {}
        self._dead_letters: dict[str, list[Job]] = {}

    async def push(self, queue: str, job: Job) -> None:
        """Append ``job`` to ``queue``."""
        self._queues.setdefault(queue, deque()).append(job)

    async def pop(self, queue: str) -> Job | None:
        """Pop the oldest job from ``queue`` if present."""
        items = self._queues.get(queue)
        if not items:
            return None
        return items.popleft()

    async def size(self, queue: str) -> int:
        """Return the waiting job count for ``queue``."""
        items = self._queues.get(queue)
        return len(items) if items else 0

    async def add_dead_letter(self, queue: str, job: Job) -> None:
        """Append ``job`` to the in-memory dead-letter list."""
        self._dead_letters.setdefault(queue, []).append(job)

    async def dead_letters(self, queue: str) -> list[Job]:
        """Return dead-lettered jobs for ``queue``."""
        return list(self._dead_letters.get(queue, ()))

    def dead_letters_sync(self, queue: str) -> list[Job]:
        """Synchronously return dead-lettered jobs for ``queue``."""
        return list(self._dead_letters.get(queue, ()))

    async def close(self) -> None:
        """No-op close for in-memory storage."""
        return None


class SqliteQueueBackend:
    """Persistent stdlib ``sqlite3`` FIFO queue backend with dead-letter table."""

    def __init__(self, path: str = ":memory:") -> None:
        """Open SQLite queue database at ``path`` and initialize tables."""
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS aether_queue_jobs (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                queue TEXT NOT NULL,
                payload_json TEXT NOT NULL
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS aether_queue_dlq (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                queue TEXT NOT NULL,
                payload_json TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    async def push(self, queue: str, job: Job) -> None:
        """Persist ``job`` at the tail of ``queue``."""
        self._conn.execute(
            "INSERT INTO aether_queue_jobs (queue, payload_json) VALUES (?, ?)",
            (queue, _serialize_job(job)),
        )
        self._conn.commit()

    async def pop(self, queue: str) -> Job | None:
        """Atomically fetch and delete the oldest job from ``queue``."""
        row = self._conn.execute(
            "SELECT seq, payload_json FROM aether_queue_jobs "
            "WHERE queue = ? ORDER BY seq ASC LIMIT 1",
            (queue,),
        ).fetchone()
        if row is None:
            return None
        seq, raw = int(row[0]), str(row[1])
        self._conn.execute("DELETE FROM aether_queue_jobs WHERE seq = ?", (seq,))
        self._conn.commit()
        return _deserialize_job(raw)

    async def size(self, queue: str) -> int:
        """Return the waiting job count for ``queue``."""
        row = self._conn.execute(
            "SELECT COUNT(*) FROM aether_queue_jobs WHERE queue = ?",
            (queue,),
        ).fetchone()
        return int(row[0]) if row is not None else 0

    async def add_dead_letter(self, queue: str, job: Job) -> None:
        """Persist a dead-lettered ``job``."""
        self._conn.execute(
            "INSERT INTO aether_queue_dlq (queue, payload_json) VALUES (?, ?)",
            (queue, _serialize_job(job)),
        )
        self._conn.commit()

    async def dead_letters(self, queue: str) -> list[Job]:
        """Return all persisted dead-lettered jobs for ``queue``."""
        return self.dead_letters_sync(queue)

    def dead_letters_sync(self, queue: str) -> list[Job]:
        """Synchronously return all persisted dead-lettered jobs for ``queue``."""
        rows = self._conn.execute(
            "SELECT payload_json FROM aether_queue_dlq "
            "WHERE queue = ? ORDER BY seq ASC",
            (queue,),
        ).fetchall()
        return [_deserialize_job(str(row[0])) for row in rows]

    async def close(self) -> None:
        """Close the SQLite connection."""
        self._conn.close()


class RedisQueueClient(Protocol):
    """Minimal async Redis client subset compatible with ``redis.asyncio.Redis``."""

    async def rpush(self, key: str, value: str) -> int:
        """Append ``value`` to the tail of Redis list ``key``."""
        ...

    async def lpop(self, key: str) -> str | bytes | None:
        """Remove and return the head element of Redis list ``key``."""
        ...

    async def llen(self, key: str) -> int:
        """Return the length of Redis list ``key``."""
        ...

    async def lrange(self, key: str, start: int, end: int) -> list[str | bytes]:
        """Return elements of Redis list ``key`` between ``start`` and ``end``."""
        ...


DEFAULT_ENQUEUE_LUA = "return redis.call('RPUSH', KEYS[1], ARGV[1])"
DEFAULT_POP_LUA = "return redis.call('LPOP', KEYS[1])"
DEFAULT_DEAD_LETTER_LUA = "return redis.call('RPUSH', KEYS[1], ARGV[1])"


@dataclass(frozen=True, slots=True)
class RedisQueueScripts:
    """Customizable atomic Lua scripts executed by ``RedisQueueBackend``."""

    enqueue: str = DEFAULT_ENQUEUE_LUA
    pop: str = DEFAULT_POP_LUA
    dead_letter: str = DEFAULT_DEAD_LETTER_LUA
    custom: Mapping[str, str] = field(default_factory=dict)


class RedisQueueBackend:
    """Redis-backed FIFO queue with optional atomic, customizable Lua scripts."""

    def __init__(
        self,
        client: RedisQueueClient,
        *,
        prefix: str = "aether:queue",
        scripts: RedisQueueScripts | None = None,
    ) -> None:
        """Wrap an async Redis client using ``prefix`` and optional Lua ``scripts``."""
        self._client = client
        self._prefix = prefix.rstrip(":")
        self._scripts = scripts
        self._custom_scripts: dict[str, str] = (
            dict(scripts.custom) if scripts is not None else {}
        )

    @property
    def scripts(self) -> RedisQueueScripts | None:
        """Return the configured ``RedisQueueScripts``, if any."""
        return self._scripts

    def register_script(self, name: str, script: str) -> None:
        """Register or replace a named custom Lua script on this backend."""
        cleaned = name.strip()
        if not cleaned or not script.strip():
            raise ValueError("Script name and Lua body must not be empty")
        self._custom_scripts[cleaned] = script

    async def run_script(
        self,
        name: str,
        *,
        keys: Sequence[str] = (),
        args: Sequence[str | int] = (),
    ) -> object:
        """Execute a registered custom Lua script atomically via Redis ``EVAL``."""
        script = self._custom_scripts.get(name)
        if script is None:
            raise KeyError(f"Unknown custom Lua script: {name!r}")
        return await self._eval_lua(script, keys, args)

    async def _eval_lua(
        self,
        script: str,
        keys: Sequence[str],
        args: Sequence[str | int],
    ) -> object:
        eval_fn = getattr(self._client, "eval", None)
        if not callable(eval_fn):
            raise RuntimeError("Redis client does not support Lua EVAL")
        outcome = eval_fn(script, len(keys), *keys, *args)
        if inspect.isawaitable(outcome):
            return await outcome
        return outcome

    def _queue_key(self, queue: str) -> str:
        return f"{self._prefix}:{queue}"

    def _dlq_key(self, queue: str) -> str:
        return f"{self._prefix}:{queue}:dlq"

    async def push(self, queue: str, job: Job) -> None:
        """Push serialized ``job`` to the Redis list (via Lua when configured)."""
        payload = _serialize_job(job)
        key = self._queue_key(queue)
        if self._scripts is not None:
            await self._eval_lua(self._scripts.enqueue, (key,), (payload,))
            return
        await self._client.rpush(key, payload)

    async def pop(self, queue: str) -> Job | None:
        """Pop and deserialize the head job (via Lua when configured)."""
        key = self._queue_key(queue)
        if self._scripts is not None:
            raw = await self._eval_lua(self._scripts.pop, (key,), ())
        else:
            raw = await self._client.lpop(key)
        if raw is None:
            return None
        if isinstance(raw, bytes):
            text = raw.decode("utf-8")
        elif isinstance(raw, str):
            text = raw
        else:
            raise TypeError(f"Expected str or bytes from Redis pop, got {type(raw)}")
        return _deserialize_job(text)

    async def size(self, queue: str) -> int:
        """Return the Redis list length for ``queue``."""
        return int(await self._client.llen(self._queue_key(queue)))

    async def add_dead_letter(self, queue: str, job: Job) -> None:
        """Push serialized dead-letter ``job`` to the Redis DLQ list."""
        payload = _serialize_job(job)
        key = self._dlq_key(queue)
        if self._scripts is not None:
            await self._eval_lua(self._scripts.dead_letter, (key,), (payload,))
            return
        await self._client.rpush(key, payload)

    async def dead_letters(self, queue: str) -> list[Job]:
        """Fetch all dead-lettered jobs from Redis for ``queue``."""
        items = await self._client.lrange(self._dlq_key(queue), 0, -1)
        result: list[Job] = []
        for raw in items:
            text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
            result.append(_deserialize_job(text))
        return result

    async def close(self) -> None:
        """Close the Redis client if it exposes an ``aclose`` or ``close`` method."""
        aclose = getattr(self._client, "aclose", None)
        if callable(aclose):
            outcome = aclose()
            if inspect.isawaitable(outcome):
                await outcome
            return None
        close = getattr(self._client, "close", None)
        if callable(close):
            outcome = close()
            if inspect.isawaitable(outcome):
                await outcome
        return None


__all__ = [
    "DEFAULT_DEAD_LETTER_LUA",
    "DEFAULT_ENQUEUE_LUA",
    "DEFAULT_POP_LUA",
    "InMemoryQueueBackend",
    "QueueBackend",
    "RedisQueueBackend",
    "RedisQueueClient",
    "RedisQueueScripts",
    "SqliteQueueBackend",
]
