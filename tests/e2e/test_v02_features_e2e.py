# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import gzip
import unittest
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated

from aether import Injectable, Module, Provider
from aether_http import (
    ASGIAdapter,
    CacheInterceptor,
    CacheTTL,
    CompressionMiddleware,
    Controller,
    Cookies,
    Get,
    LoggingMiddleware,
    Query,
    RateLimitConfig,
    RateLimitGuard,
    Request,
    RequestIdMiddleware,
    ResponseHeader,
    ServerSentEvent,
    SSEResponse,
    StreamingResponse,
    TimeoutInterceptor,
    UseGuards,
    UseInterceptors,
)
from aether_jobs import Cron, ScheduleModule, next_cron_delay
from aether_testing import TestApplication, TestHttpClient


@Injectable()
class _CounterService:
    def __init__(self) -> None:
        self.calls = 0

    def next_count(self) -> int:
        self.calls += 1
        return self.calls


@Controller("/v2")
class _V02Controller:
    def __init__(self, counter: _CounterService) -> None:
        self._counter = counter

    @Get("/cookies-and-tags")
    @ResponseHeader("X-Aether-Version", "0.2.0")
    async def cookies_and_tags(
        self,
        request: Request,
        session: Annotated[str | None, Cookies()] = None,
        tag: Annotated[list[int] | None, Query()] = None,
    ) -> dict[str, object]:
        return {
            "session": session,
            "tags": tag or [],
            "request_id": request.state.get("request_id"),
        }

    @Get("/big")
    async def big_payload(self) -> dict[str, str]:
        return {"payload": "a" * 1024}

    @Get("/cached")
    @UseInterceptors(CacheInterceptor)
    @CacheTTL(10.0)
    async def cached(self) -> dict[str, int]:
        return {"count": self._counter.next_count()}

    @Get("/slow")
    @UseInterceptors(TimeoutInterceptor)
    async def slow(self) -> dict[str, str]:
        await asyncio.sleep(0.1)
        return {"status": "done"}

    @Get("/limited")
    @UseGuards(RateLimitGuard)
    async def limited(self) -> dict[str, bool]:
        return {"ok": True}

    @Get("/stream")
    async def stream(self) -> StreamingResponse:
        async def _chunks() -> AsyncIterator[bytes]:
            yield b"chunk-1:"
            yield b"chunk-2"

        return StreamingResponse(_chunks(), media_type="text/plain")

    @Get("/events")
    async def sse(self) -> StreamingResponse:
        async def _events() -> AsyncIterator[ServerSentEvent]:
            yield ServerSentEvent(data="hello", event="greeting", id="1")

        return SSEResponse(_events())


@Injectable()
class _CronJob:
    @Cron("*/5 * * * *")
    async def run(self) -> None:
        return None


@Module(
    imports=[ScheduleModule.for_root(jobs=[_CronJob])],
    controllers=[_V02Controller],
    providers=[
        _CounterService,
        Provider(provide=CacheInterceptor, use_factory=CacheInterceptor),
        Provider(
            provide=TimeoutInterceptor,
            use_factory=lambda: TimeoutInterceptor(seconds=0.02),
        ),
        Provider(
            provide=RateLimitConfig,
            use_value=RateLimitConfig(max_requests=2, window_seconds=60.0),
        ),
        RateLimitGuard,
    ],
)
class _V02Module:
    pass


class V02FeaturesE2ETests(unittest.IsolatedAsyncioTestCase):
    """End-to-end tests covering all 10 v0.2 features."""

    async def test_all_v02_features(self) -> None:
        """Verify rate limit, compression, logging, timeout, cache, SSE, and cron."""
        async with TestApplication(_V02Module) as test_app:
            adapter = ASGIAdapter(test_app.application)
            adapter.use(RequestIdMiddleware())
            adapter.use(LoggingMiddleware())
            adapter.use(CompressionMiddleware(minimum_size=128))
            client = TestHttpClient(adapter)

            # 1 & 2: Cookies, multi-value query list, RequestId, @ResponseHeader
            meta = await client.get(
                "/v2/cookies-and-tags?tag=1&tag=2",
                headers={"cookie": "session=abc123", "x-request-id": "req-xyz"},
            )
            self.assertEqual(meta.status_code, 200)
            self.assertEqual(meta.headers["x-request-id"], "req-xyz")
            self.assertEqual(meta.headers["x-aether-version"], "0.2.0")
            self.assertEqual(
                meta.json(),
                {"session": "abc123", "tags": [1, 2], "request_id": "req-xyz"},
            )

            # 3: CompressionMiddleware
            compressed = await client.get(
                "/v2/big", headers={"accept-encoding": "gzip"}
            )
            self.assertEqual(compressed.status_code, 200)
            self.assertEqual(compressed.headers["content-encoding"], "gzip")
            self.assertEqual(compressed.headers["vary"], "Accept-Encoding")
            decompressed = gzip.decompress(compressed.body)
            self.assertIn(b'"payload"', decompressed)

            # 4: CacheInterceptor + @CacheTTL
            first_cache = await client.get("/v2/cached")
            second_cache = await client.get("/v2/cached")
            self.assertEqual(first_cache.json(), {"count": 1})
            self.assertEqual(second_cache.json(), {"count": 1})

            # 5: TimeoutInterceptor (408)
            timed_out = await client.get("/v2/slow")
            self.assertEqual(timed_out.status_code, 408)

            # 6: RateLimitGuard (429 after 2 requests)
            self.assertEqual((await client.get("/v2/limited")).status_code, 200)
            self.assertEqual((await client.get("/v2/limited")).status_code, 200)
            self.assertEqual((await client.get("/v2/limited")).status_code, 429)

            # 7: StreamingResponse
            streamed = await client.get("/v2/stream")
            self.assertEqual(streamed.status_code, 200)
            self.assertEqual(streamed.body, b"chunk-1:chunk-2")

            # 8: SSEResponse
            sse = await client.get("/v2/events")
            self.assertEqual(sse.status_code, 200)
            self.assertEqual(sse.text, "id: 1\nevent: greeting\ndata: hello\n\n")

            # 9 & 10: Cron expression delay calculation
            now = datetime(2026, 12, 13, 10, 2, 0, tzinfo=UTC)
            self.assertEqual(next_cron_delay("*/5 * * * *", now=now), 180.0)
