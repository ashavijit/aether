# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from aether import (
    Application,
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitOpenError,
    CircuitState,
    Module,
    PageRequest,
    Retry,
    paginate,
    retry_async,
)
from aether_http import (
    ASGIAdapter,
    Controller,
    CORSMiddleware,
    DiskHealthIndicator,
    ETagMiddleware,
    FileResponse,
    Form,
    Get,
    HealthCheckService,
    LowercasePipe,
    MemoryHealthIndicator,
    Post,
    Query,
    Response,
    TrimPipe,
    UsePipes,
    Version,
)
from aether_testing import TestHttpClient


@dataclass(frozen=True, slots=True)
class LoginForm:
    username: str
    role: str = "member"


class V03FeaturesE2ETests(unittest.IsolatedAsyncioTestCase):
    async def test_circuit_breaker_lifecycle(self) -> None:
        breaker = CircuitBreaker(
            CircuitBreakerConfig(
                failure_threshold=2,
                recovery_seconds=0.02,
            )
        )
        self.assertEqual(breaker.state, CircuitState.CLOSED)

        async def fail() -> str:
            raise RuntimeError("boom")

        async def succeed() -> str:
            return "ok"

        with self.assertRaises(RuntimeError):
            await breaker.call(fail)
        with self.assertRaises(RuntimeError):
            await breaker.call(fail)
        self.assertEqual(breaker.state, CircuitState.OPEN)

        with self.assertRaises(CircuitOpenError):
            await breaker.call(succeed)

        await asyncio.sleep(0.03)
        self.assertEqual(breaker.state, CircuitState.HALF_OPEN)
        self.assertEqual(await breaker.call(succeed), "ok")
        self.assertEqual(breaker.state, CircuitState.CLOSED)

        # Verify HALF_OPEN failure re-opens the circuit
        with self.assertRaises(RuntimeError):
            await breaker.call(fail)
        with self.assertRaises(RuntimeError):
            await breaker.call(fail)
        await asyncio.sleep(0.03)
        with self.assertRaises(RuntimeError):
            await breaker.call(fail)
        self.assertEqual(breaker.state, CircuitState.OPEN)

    async def test_retry_async_and_decorator(self) -> None:
        with self.assertRaises(ValueError):
            await retry_async(lambda: asyncio.sleep(0), attempts=0)
        with self.assertRaises(ValueError):
            await retry_async(lambda: asyncio.sleep(0), delay_seconds=-1.0)

        attempts_seen = 0

        @Retry(attempts=3, delay_seconds=0.001, backoff=2.0, exceptions=(ValueError,))
        async def flaky() -> str:
            nonlocal attempts_seen
            attempts_seen += 1
            if attempts_seen < 3:
                raise ValueError("try again")
            return "recovered"

        self.assertEqual(await flaky(), "recovered")
        self.assertEqual(attempts_seen, 3)

        @Retry(attempts=2, delay_seconds=0.001, exceptions=(ValueError,))
        async def always_fails() -> str:
            raise ValueError("still broken")

        with self.assertRaises(ValueError):
            await always_fails()

    def test_pagination_helper(self) -> None:
        with self.assertRaises(ValueError):
            PageRequest(page=0)
        with self.assertRaises(ValueError):
            PageRequest(page_size=0)

        items = [1, 2, 3, 4, 5]
        page1 = paginate(items, PageRequest(page=1, page_size=2))
        self.assertEqual(page1.items, [1, 2])
        self.assertEqual(page1.total, 5)
        self.assertEqual(page1.total_pages, 3)

        page3 = paginate(items, PageRequest(page=3, page_size=2))
        self.assertEqual(page3.items, [5])

        empty_page = paginate([], PageRequest(page=1, page_size=10))
        self.assertEqual(empty_page.total, 0)
        self.assertEqual(empty_page.total_pages, 1)

    async def test_application_is_ready(self) -> None:
        @Module()
        class EmptyModule:
            pass

        app = Application(EmptyModule)
        self.assertFalse(app.is_ready)
        await app.start()
        self.assertTrue(app.is_ready)
        await app.close()
        self.assertFalse(app.is_ready)

    async def test_versioning_form_file_pipes_etag_cors_and_health(self) -> None:
        with self.assertRaises(ValueError):
            Version("")

        with tempfile.TemporaryDirectory() as tmpdir:
            sample_file = Path(tmpdir) / "hello.txt"
            sample_file.write_text("hello file body", encoding="utf-8")

            @Version("1")
            @Controller("/items")
            class ItemsController:
                @Get("/")
                async def list_v1(self) -> dict[str, str]:
                    return {"version": "1"}

                @Version(["1", "2"])
                @Get("/multi")
                async def multi(self) -> dict[str, str]:
                    return {"ok": "yes"}

                @Post("/login")
                async def login(
                    self,
                    payload: Annotated[LoginForm, Form()],
                    username: Annotated[str, Form("username")],
                ) -> dict[str, str]:
                    return {
                        "username": username,
                        "role": payload.role,
                    }

                @Get("/download")
                async def download(self) -> Response:
                    return FileResponse(sample_file, filename="download.txt")

                @UsePipes(TrimPipe(), LowercasePipe())
                @Get("/search")
                async def search(self, q: Annotated[str, Query()]) -> dict[str, str]:
                    return {"q": q}

                @Get("/health/ok")
                async def health_ok(self) -> Response:
                    service = HealthCheckService(
                        [
                            MemoryHealthIndicator(
                                max_rss_bytes=10 * 1024 * 1024 * 1024
                            ),
                            DiskHealthIndicator(path=tmpdir, min_free_bytes=1),
                        ]
                    )
                    return await service.check()

                @Get("/health/fail")
                async def health_fail(self) -> Response:
                    service = HealthCheckService(
                        [
                            MemoryHealthIndicator(max_rss_bytes=1),
                            DiskHealthIndicator(path=tmpdir, min_free_bytes=10**18),
                        ]
                    )
                    return await service.check()

            @Module(controllers=[ItemsController])
            class AppModule:
                pass

            adapter = ASGIAdapter(Application(AppModule))
            with self.assertRaises(ValueError):
                adapter.enable_versioning("")

            adapter.enable_versioning("v")
            adapter.use(
                CORSMiddleware(
                    allow_origins=["https://example.com"],
                    expose_headers=["ETag", "X-Request-Id"],
                    max_age=600,
                )
            )
            adapter.use(ETagMiddleware())

            async with TestHttpClient(adapter) as client:
                # 1. API Versioning
                v1_res = await client.get("/v1/items")
                self.assertEqual(v1_res.status_code, 200)
                self.assertEqual(v1_res.json(), {"version": "1"})

                multi_v2 = await client.get("/v2/items/multi")
                self.assertEqual(multi_v2.status_code, 200)
                self.assertEqual(multi_v2.json(), {"ok": "yes"})

                # 2. Form body binding
                form_res = await client.post(
                    "/v1/items/login",
                    body=b"username=alice&role=admin",
                    headers={"content-type": "application/x-www-form-urlencoded"},
                )
                self.assertEqual(form_res.status_code, 201)
                self.assertEqual(
                    form_res.json(), {"username": "alice", "role": "admin"}
                )

                bad_form = await client.post(
                    "/v1/items/login",
                    body=b"\xff\xfe",
                    headers={"content-type": "application/x-www-form-urlencoded"},
                )
                self.assertEqual(bad_form.status_code, 400)

                # 3. FileResponse
                file_res = await client.get("/v1/items/download")
                self.assertEqual(file_res.status_code, 200)
                self.assertEqual(file_res.text, "hello file body")
                self.assertIn("text/plain", file_res.headers.get("content-type", ""))
                self.assertEqual(
                    file_res.headers.get("content-disposition"),
                    'attachment; filename="download.txt"',
                )

                with self.assertRaises(FileNotFoundError):
                    FileResponse(Path(tmpdir) / "missing.txt")

                # 4. TrimPipe + LowercasePipe
                search_res = await client.get("/v1/items/search?q=%20%20HeLLo%20")
                self.assertEqual(search_res.status_code, 200)
                self.assertEqual(search_res.json(), {"q": "hello"})

                # 5. ETagMiddleware + CORSMiddleware expose_headers/max_age
                cors_res = await client.get(
                    "/v1/items",
                    headers={"origin": "https://example.com"},
                )
                self.assertEqual(cors_res.status_code, 200)
                self.assertEqual(
                    cors_res.headers.get("access-control-expose-headers"),
                    "ETag, X-Request-Id",
                )
                self.assertEqual(
                    cors_res.headers.get("access-control-max-age"),
                    "600",
                )
                etag = cors_res.headers.get("etag", "")
                self.assertTrue(etag.startswith('"') and etag.endswith('"'))

                not_modified = await client.get(
                    "/v1/items",
                    headers={"if-none-match": etag},
                )
                self.assertEqual(not_modified.status_code, 304)
                self.assertEqual(not_modified.body, b"")

                # 6. MemoryHealthIndicator + DiskHealthIndicator
                ok_health = await client.get("/v1/items/health/ok")
                self.assertEqual(ok_health.status_code, 200)
                ok_payload = ok_health.json()
                assert isinstance(ok_payload, dict)
                self.assertEqual(ok_payload["status"], "ok")

                fail_health = await client.get("/v1/items/health/fail")
                self.assertEqual(fail_health.status_code, 503)
                fail_payload = fail_health.json()
                assert isinstance(fail_payload, dict)
                self.assertEqual(fail_payload["status"], "error")
