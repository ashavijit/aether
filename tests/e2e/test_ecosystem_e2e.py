# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import unittest
from dataclasses import dataclass
from typing import Annotated

from aether import (
    Injectable,
    Module,
    Reflector,
    SetMetadata,
)
from aether_database import DatabaseAdapter, DatabaseModule
from aether_events import EventBus, EventsModule, MessageBus, MessagePattern, OnEvent
from aether_http import (
    ASGIAdapter,
    Body,
    Controller,
    CORSMiddleware,
    ExecutionContext,
    Get,
    HealthCheckService,
    NotFoundException,
    Param,
    ParseIntPipe,
    Post,
    RedirectResponse,
    Response,
    SubscribeMessage,
    UseGuards,
    UsePipes,
    ValidationPipe,
    WebSocketGateway,
    WebSocketSession,
)
from aether_jobs import Interval, ScheduleModule
from aether_redis import CacheStore, RedisConfig, RedisModule
from aether_testing import TestApplication, TestHttpClient


@dataclass(frozen=True, slots=True)
class _PydanticLikeModel:
    """Minimal duck-typed model exposing ``model_validate`` like Pydantic v2."""

    title: str

    @classmethod
    def model_validate(cls, data: object) -> _PydanticLikeModel:
        if not isinstance(data, dict) or not isinstance(data.get("title"), str):
            raise ValueError("title must be a string")
        return cls(title=data["title"])


def _Roles(*roles: str) -> object:
    return SetMetadata("roles", roles)


@Injectable()
class _RolesGuard:
    def __init__(self, reflector: Reflector) -> None:
        self._reflector = reflector

    async def can_activate(self, context: ExecutionContext) -> bool:
        required = self._reflector.get_all_and_override(
            "roles", [context.get_handler(), context.get_class()]
        )
        if not required:
            return True
        request = context.switch_to_http().get_request()
        return request.headers.get("x-role") in tuple(required)  # type: ignore[arg-type]


@Controller("/ecosystem")
@UseGuards(_RolesGuard)
@UsePipes(ValidationPipe)
class _EcosystemController:
    def __init__(
        self,
        db: DatabaseAdapter,
        cache: CacheStore,
        events: EventBus,
        rpc: MessageBus,
    ) -> None:
        self._db = db
        self._cache = cache
        self._events = events
        self._rpc = rpc

    @Get("/item/{item_id}")
    @UsePipes(ParseIntPipe)
    async def get_item(self, item_id: Annotated[int, Param()]) -> dict[str, object]:
        return {"item_id": item_id}

    @Post("/model")
    @SetMetadata("roles", ("admin",))
    async def create_model(
        self, payload: Annotated[_PydanticLikeModel, Body()]
    ) -> dict[str, object]:
        await self._db.execute("CREATE TABLE IF NOT EXISTS notes (title TEXT NOT NULL)")
        await self._db.execute("INSERT INTO notes (title) VALUES (?)", [payload.title])
        await self._cache.set("last_title", payload.title, ttl_seconds=60.0)
        await self._events.publish("note.created", payload.title)
        rpc_reply = await self._rpc.send("notes.count", None)
        rows = await self._db.fetch_all("SELECT title FROM notes")
        return {
            "cached": await self._cache.get("last_title"),
            "rows": rows,
            "rpc": rpc_reply,
        }


@WebSocketGateway("/ws/echo")
class _EchoGateway:
    @SubscribeMessage("ping")
    async def on_ping(
        self, session: WebSocketSession, data: object
    ) -> dict[str, object]:
        return {"event": "pong", "data": data}


@Injectable()
class _DemoListeners:
    def __init__(self) -> None:
        self.received: list[object] = []

    @OnEvent("note.created")
    async def handle_note(self, payload: object) -> None:
        self.received.append(payload)

    @MessagePattern("notes.count")
    async def count_notes(self, _: object) -> int:
        return len(self.received)


@Injectable()
class _DemoJob:
    def __init__(self) -> None:
        self.ticks = 0

    @Interval(0.01)
    async def tick(self) -> None:
        self.ticks += 1


@Module(
    imports=[
        DatabaseModule.for_root(":memory:"),
        RedisModule.for_root_async(use_factory=lambda: RedisConfig(url="redis://test")),
        EventsModule.for_root(listeners=[_DemoListeners]),
        ScheduleModule.for_root(jobs=[_DemoJob]),
    ],
    controllers=[_EcosystemController, _EchoGateway],
    providers=[Reflector, _RolesGuard, ValidationPipe],
)
class _EcosystemAppModule:
    pass


@Controller("/security")
class _SecurityController:
    @Get("/redirect")
    async def go_docs(self) -> Response:
        return RedirectResponse("/docs")

    @Post("/upload")
    async def upload(
        self, payload: Annotated[dict[str, object], Body()]
    ) -> dict[str, object]:
        return payload

    @Get("/missing")
    async def missing(self) -> dict[str, str]:
        raise NotFoundException("Item missing")

    @Get("/health")
    async def health(self) -> Response:
        class _OkIndicator:
            name = "db"

            async def check(self) -> dict[str, object]:
                return {"status": "up"}

        service = HealthCheckService([_OkIndicator()])
        return await service.check()


@Module(controllers=[_SecurityController])
class _SecurityModule:
    pass


class EcosystemE2ETests(unittest.IsolatedAsyncioTestCase):
    """End-to-end tests for pipes, reflection, dynamic modules, WS, events, and jobs."""

    async def test_pipes_reflection_dynamic_modules_events_jobs_db_redis_and_ws(
        self,
    ) -> None:
        """Exercise the full Nest-like ecosystem in one TestApplication."""
        async with TestApplication(_EcosystemAppModule) as test_app:
            listeners = await test_app.resolve(_DemoListeners)
            job = await test_app.resolve(_DemoJob)
            assert isinstance(listeners, _DemoListeners)
            assert isinstance(job, _DemoJob)

            client = test_app.create_http_client()

            bad_id = await client.get("/ecosystem/item/not-an-int")
            self.assertEqual(bad_id.status_code, 422)

            good_id = await client.get("/ecosystem/item/42")
            self.assertEqual(good_id.status_code, 200)
            self.assertEqual(good_id.json(), {"item_id": 42})

            denied = await client.post("/ecosystem/model", json={"title": "hello"})
            self.assertEqual(denied.status_code, 403)

            invalid_body = await client.post(
                "/ecosystem/model",
                json={"title": 123},
                headers={"x-role": "admin"},
            )
            self.assertEqual(invalid_body.status_code, 422)

            ok = await client.post(
                "/ecosystem/model",
                json={"title": "hello"},
                headers={"x-role": "admin"},
            )
            self.assertEqual(ok.status_code, 201)
            self.assertEqual(
                ok.json(),
                {
                    "cached": "hello",
                    "rows": [{"title": "hello"}],
                    "rpc": 1,
                },
            )
            self.assertEqual(listeners.received, ["hello"])

            async with client.websocket("/ws/echo") as ws:
                await ws.send_json({"event": "ping", "data": {"msg": "hi"}})
                reply = await ws.receive_json()
                self.assertEqual(reply, {"event": "pong", "data": {"msg": "hi"}})

            await asyncio.sleep(0.03)
            self.assertGreaterEqual(job.ticks, 1)

    async def test_cors_redirect_and_max_body_bytes(self) -> None:
        """Verify CORSMiddleware, RedirectResponse, and 413 payload limit."""
        async with TestApplication(_SecurityModule) as test_app:
            adapter = ASGIAdapter(test_app.application, max_body_bytes=32)
            adapter.use(CORSMiddleware(allow_origins=("https://app.test",)))
            client = TestHttpClient(adapter)

            preflight = await client.options(
                "/security/redirect",
                headers={"origin": "https://app.test"},
            )
            self.assertEqual(preflight.status_code, 204)
            self.assertEqual(
                preflight.headers["access-control-allow-origin"], "https://app.test"
            )

            redirect = await client.get(
                "/security/redirect",
                headers={"origin": "https://app.test"},
            )
            self.assertEqual(redirect.status_code, 302)
            self.assertEqual(redirect.headers["location"], "/docs")
            self.assertEqual(
                redirect.headers["access-control-allow-origin"], "https://app.test"
            )

            too_big = await client.post(
                "/security/upload",
                body=b'{"data": "' + b"x" * 64 + b'"}',
            )
            self.assertEqual(too_big.status_code, 413)

    async def test_global_prefix_health_check_and_typed_exceptions(self) -> None:
        """Verify set_global_prefix, HealthCheckService, and NotFoundException."""
        async with TestApplication(_SecurityModule) as test_app:
            adapter = ASGIAdapter(test_app.application).set_global_prefix("/api/v1")
            client = TestHttpClient(adapter)

            health = await client.get("/api/v1/security/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(
                health.json(),
                {"status": "ok", "details": {"db": {"status": "up"}}},
            )

            missing = await client.get("/api/v1/security/missing")
            self.assertEqual(missing.status_code, 404)
            self.assertEqual(missing.json(), {"detail": "Item missing"})
