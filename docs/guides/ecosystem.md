<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Ecosystem, pipes, reflection, and transports

This guide covers Aether's Nest-inspired ecosystem packages and advanced HTTP features in `v0.1.0`.

## Validation pipes and Pydantic models

Use `@UsePipes(...)` on a controller or route handler with `ValidationPipe`, `ParseIntPipe`, `ParseBoolPipe`, `DefaultValuePipe`, or custom `PipeTransform` implementations:

```python
from typing import Annotated

from aether_http import Body, Controller, Get, Param, ParseIntPipe, Post, UsePipes, ValidationPipe


@Controller("/items")
@UsePipes(ValidationPipe)
class ItemsController:
    @Get("/{item_id}")
    @UsePipes(ParseIntPipe)
    async def get_item(self, item_id: Annotated[int, Param()]) -> dict[str, int]:
        return {"item_id": item_id}

    @Post("/")
    async def create_item(self, payload: Annotated[MyPydanticOrDataclass, Body()]) -> object:
        return payload
```

`ValidationPipe` validates dataclasses, enums, lists, dicts, scalars, and optional Pydantic v2 models exposing `model_validate` without making Pydantic a required core dependency.

## Custom metadata, `Reflector`, and `ExecutionContext`

Attach custom metadata with `@SetMetadata(key, value)` and read it inside guards or interceptors via `Reflector` and `ExecutionContext`:

```python
from aether import Injectable, Reflector, SetMetadata
from aether_http import ExecutionContext


@Injectable()
class RolesGuard:
    def __init__(self, reflector: Reflector) -> None:
        self._reflector = reflector

    async def can_activate(self, context: ExecutionContext) -> bool:
        roles = self._reflector.get_all_and_override(
            "roles", [context.get_handler(), context.get_class()]
        )
        if not roles:
            return True
        request = context.switch_to_http().get_request()
        return request.headers.get("x-role") in tuple(roles)
```

## Dynamic modules (`for_root` / `for_root_async`)

Modules can be configured programmatically using `DynamicModule`:

```python
from aether import Module
from aether_database import DatabaseModule
from aether_redis import RedisConfig, RedisModule


@Module(
    imports=[
        DatabaseModule.for_root("sqlite:///app.db"),
        RedisModule.for_root_async(
            use_factory=lambda: RedisConfig(url="redis://localhost:6379/0"),
        ),
    ]
)
class AppModule:
    pass
```

## WebSockets

Declare WebSocket gateways with `@WebSocketGateway` and `@SubscribeMessage`:

```python
from aether_http import SubscribeMessage, WebSocketGateway, WebSocketSession


@WebSocketGateway("/ws/chat")
class ChatGateway:
    @SubscribeMessage("ping")
    async def on_ping(
        self, session: WebSocketSession, data: object
    ) -> dict[str, object]:
        return {"event": "pong", "data": data}
```

Test gateways in-process with `async with client.websocket("/ws/chat") as ws:`.

## Events, RPC, and scheduled jobs

- `EventsModule.for_root(listeners=[MyListeners])` auto-registers `@OnEvent("topic")` and `@MessagePattern("rpc.topic")` methods on `EventBus` and `MessageBus`.
- `ScheduleModule.for_root(jobs=[MyJob])` auto-registers `@Interval(seconds)` methods on `SchedulerService` and cancels tasks deterministically on shutdown.

## Global prefix, CORS, health checks, and HTTP exceptions

- `adapter.set_global_prefix("/api/v1")` prefixes all compiled controller routes.
- `adapter.use(CORSMiddleware(allow_origins=("https://app.example",)))` handles CORS headers and preflight `OPTIONS` requests.
- `HealthCheckService` aggregates `HealthIndicator` checks into HTTP `200` / `503` responses.
- Built-in exceptions: `BadRequestException` (400), `UnauthorizedException` (401), `ForbiddenException` (403), `NotFoundException` (404), `ConflictException` (409), `RequestValidationError` (422), `InternalServerErrorException` (500).
