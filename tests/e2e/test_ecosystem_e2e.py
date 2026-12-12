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
    Body,
    Controller,
    ExecutionContext,
    Get,
    Param,
    ParseIntPipe,
    Post,
    SubscribeMessage,
    UseGuards,
    UsePipes,
    ValidationPipe,
    WebSocketGateway,
    WebSocketSession,
)
from aether_jobs import Interval, ScheduleModule, SchedulerService
from aether_redis import CacheStore, RedisModule
from aether_testing import TestApplication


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
        self.ticks = 0

    @OnEvent("note.created")
    async def handle_note(self, payload: object) -> None:
        self.received.append(payload)

    @MessagePattern("notes.count")
    async def count_notes(self, _: object) -> int:
        return len(self.received)

    @Interval(0.01)
    async def tick(self) -> None:
        self.ticks += 1


@Module(
    imports=[
        DatabaseModule.for_root(":memory:"),
        RedisModule.for_root("redis://localhost:6379/0"),
        EventsModule.for_root(),
        ScheduleModule.for_root(),
    ],
    controllers=[_EcosystemController, _EchoGateway],
    providers=[Reflector, _RolesGuard, ValidationPipe, _DemoListeners],
)
class _EcosystemAppModule:
    pass


class EcosystemE2ETests(unittest.IsolatedAsyncioTestCase):
    """End-to-end tests for pipes, reflection, dynamic modules, WS, events, and jobs."""

    async def test_pipes_reflection_dynamic_modules_events_jobs_db_redis_and_ws(
        self,
    ) -> None:
        """Exercise the full Nest-like ecosystem in one TestApplication."""
        async with TestApplication(_EcosystemAppModule) as test_app:
            events = await test_app.resolve(EventBus)
            rpc = await test_app.resolve(MessageBus)
            scheduler = await test_app.resolve(SchedulerService)
            listeners = await test_app.resolve(_DemoListeners)
            assert isinstance(events, EventBus)
            assert isinstance(rpc, MessageBus)
            assert isinstance(scheduler, SchedulerService)
            assert isinstance(listeners, _DemoListeners)

            events.register_handlers(listeners)
            rpc.register_handlers(listeners)
            scheduler.register_handlers(listeners)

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
            self.assertGreaterEqual(listeners.ticks, 1)
