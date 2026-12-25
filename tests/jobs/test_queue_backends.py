# Copyright (c) 2026 Aether contributors.
# Version: 0.1.1
"""Tests for pluggable queue backends (InMemory, SQLite, Redis) and concurrency."""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from collections import deque
from pathlib import Path

from aether import Injectable, Module
from aether_jobs import (
    Job,
    JobStatus,
    Process,
    Processor,
    QueueModule,
    QueueService,
    RedisQueueBackend,
    RedisQueueScripts,
    SqliteQueueBackend,
)
from aether_testing import TestApplication


class FakeAsyncRedis:
    """Minimal in-memory fake implementing ``RedisQueueClient``."""

    def __init__(self) -> None:
        self._lists: dict[str, deque[str]] = {}
        self.closed = False

    async def rpush(self, key: str, value: str) -> int:
        bucket = self._lists.setdefault(key, deque())
        bucket.append(value)
        return len(bucket)

    async def lpop(self, key: str) -> str | bytes | None:
        bucket = self._lists.get(key)
        if not bucket:
            return None
        return bucket.popleft()

    async def llen(self, key: str) -> int:
        bucket = self._lists.get(key)
        return len(bucket) if bucket else 0

    async def lrange(self, key: str, start: int, end: int) -> list[str | bytes]:
        bucket: list[str | bytes] = list(self._lists.get(key, ()))
        if end == -1:
            return bucket[start:]
        return bucket[start : end + 1]

    async def aclose(self) -> None:
        self.closed = True


class FakeLuaRedis(FakeAsyncRedis):
    """Fake async Redis client recording Lua ``EVAL`` invocations."""

    def __init__(self) -> None:
        super().__init__()
        self.eval_calls: list[tuple[str, int, tuple[str | int, ...]]] = []

    async def eval(
        self, script: str, numkeys: int, *keys_and_args: str | int
    ) -> object:
        self.eval_calls.append((script, numkeys, keys_and_args))
        key = str(keys_and_args[0])
        if "ENQUEUE" in script or "RPUSH" in script:
            return await self.rpush(key, str(keys_and_args[1]))
        if "POP" in script or "LPOP" in script:
            return await self.lpop(key)
        return "custom-ok"


class QueueBackendTests(unittest.IsolatedAsyncioTestCase):
    """Cover SQLite persistence, Redis queue backend, retries, DLQ, and concurrency."""

    async def test_sqlite_backend_persists_jobs_and_dlq(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "jobs.db")

            producer = QueueService(backend=SqliteQueueBackend(db_path))
            await producer.enqueue("emails", "welcome", {"to": "ada@example.com"})
            await producer.enqueue("emails", "unknown", {"x": 1}, max_attempts=1)
            await producer.backend.close()

            # Re-open SQLite file simulating a worker restart.
            @Injectable()
            @Processor("emails")
            class EmailProcessor:
                @Process("welcome")
                async def welcome(self, job: Job) -> dict[str, object]:
                    return {"sent": job.payload}

            consumer = QueueService(backend=SqliteQueueBackend(db_path))
            consumer.register_processor(EmailProcessor())

            processed = await consumer.drain("emails")
            self.assertEqual(len(processed), 2)
            self.assertEqual(processed[0].status, JobStatus.COMPLETED)
            self.assertEqual(processed[0].result, {"sent": {"to": "ada@example.com"}})
            self.assertEqual(processed[1].status, JobStatus.DEAD_LETTER)

            dlq = await consumer.dead_letters_async("emails")
            self.assertEqual(len(dlq), 1)
            self.assertEqual(dlq[0].name, "unknown")
            await consumer.backend.close()

    async def test_redis_backend_retries_and_closes_cleanly(self) -> None:
        redis = FakeAsyncRedis()
        backend = RedisQueueBackend(redis, prefix="test:q")
        service = QueueService(retry_delay=0.001, backend=backend)

        attempts = 0

        @Injectable()
        @Processor("billing")
        class BillingProcessor:
            @Process("charge")
            async def charge(self, job: Job) -> str:
                nonlocal attempts
                attempts += 1
                if attempts == 1:
                    raise RuntimeError("transient gateway error")
                return f"charged:{job.payload}"

        service.register_processor(BillingProcessor())
        await service.enqueue("billing", "charge", "inv_1", max_attempts=3)

        results = await service.drain("billing")
        self.assertEqual(attempts, 2)
        self.assertEqual(results[-1].status, JobStatus.COMPLETED)
        self.assertEqual(results[-1].result, "charged:inv_1")

        # Permanently failing job goes to Redis DLQ list.
        await service.enqueue("billing", "missing", "x", max_attempts=1)
        await service.drain("billing")
        dlq = await service.dead_letters_async("billing")
        self.assertEqual(len(dlq), 1)
        self.assertEqual(dlq[0].name, "missing")

        await backend.close()
        self.assertTrue(redis.closed)

    async def test_queue_module_concurrency_processes_jobs(self) -> None:
        seen: list[object] = []
        done = asyncio.Event()

        @Injectable()
        @Processor("work")
        class WorkProcessor:
            @Process("run")
            async def run(self, job: Job) -> object:
                await asyncio.sleep(0.005)
                seen.append(job.payload)
                if len(seen) == 4:
                    done.set()
                return job.payload

        @Module(
            imports=[
                QueueModule.for_root(
                    processors=[WorkProcessor],
                    concurrency=4,
                    retry_delay=0.001,
                )
            ]
        )
        class AppModule:
            pass

        async with TestApplication(AppModule) as app:
            queue = await app.resolve(QueueService)
            self.assertEqual(queue.concurrency, 4)
            for idx in range(4):
                await queue.enqueue("work", "run", idx)
            await asyncio.wait_for(done.wait(), timeout=2.0)

        self.assertEqual(sorted(int(str(item)) for item in seen), [0, 1, 2, 3])

    async def test_redis_backend_custom_lua_scripts(self) -> None:
        redis = FakeLuaRedis()
        scripts = RedisQueueScripts(
            enqueue="-- ENQUEUE\nreturn redis.call('RPUSH', KEYS[1], ARGV[1])",
            pop="-- POP\nreturn redis.call('LPOP', KEYS[1])",
            dead_letter="-- ENQUEUE DLQ\nreturn redis.call('RPUSH', KEYS[1], ARGV[1])",
            custom={"dedup_push": "return 'custom-ok'"},
        )
        backend = RedisQueueBackend(redis, prefix="app:q", scripts=scripts)
        self.assertIs(backend.scripts, scripts)

        service = QueueService(backend=backend)
        await service.enqueue("emails", "welcome", {"to": "grace@example.com"})
        self.assertEqual(await backend.size("emails"), 1)

        job = await service.process_next("emails")
        self.assertIsNotNone(job)
        assert job is not None
        self.assertEqual(job.status, JobStatus.DEAD_LETTER)
        self.assertEqual(len(await backend.dead_letters("emails")), 1)

        result = await backend.run_script(
            "dedup_push", keys=("app:q:emails",), args=("job_1",)
        )
        self.assertEqual(result, "custom-ok")

        backend.register_script("ping_lua", "return 'custom-ok'")
        self.assertEqual(
            await backend.run_script("ping_lua", keys=("app:q:emails",)),
            "custom-ok",
        )
        with self.assertRaises(KeyError):
            await backend.run_script("missing")
        with self.assertRaises(ValueError):
            backend.register_script("", "")

        # Ensure push, pop, dead_letter, and custom scripts all invoked EVAL.
        self.assertGreaterEqual(len(redis.eval_calls), 5)


if __name__ == "__main__":
    unittest.main()
