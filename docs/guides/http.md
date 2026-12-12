<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# HTTP controllers and API documentation

`aether-http` is an optional ASGI capability. It adds controllers, routing, request binding, guards, interceptors, middleware, exception filters, OpenAPI, Swagger UI, and ReDoc. Core and DI do not import it.

## Install and run

`asyncio` is part of Python 3.12+; it is not a package dependency. Install the optional server extra only when running an ASGI app over the network:

```bash
uv add 'aether[server]'
uv run uvicorn service:app --reload
```

The ASGI server sends lifespan events to start and close the Aether application. If lifespan support is disabled, the adapter starts on the first HTTP request.

## Declare controllers and routes

```python
from dataclasses import dataclass
from typing import Annotated

from aether import Application, Injectable, Module
from aether_http import (
    ASGIAdapter,
    Body,
    Controller,
    Get,
    Param,
    Post,
    Query,
)


@dataclass(frozen=True, slots=True)
class CreateUser:
    name: str
    age: int


@Injectable()
class UserService:
    async def get(self, user_id: int, search: str | None) -> dict[str, object]:
        """Find a user and return its public representation."""
        return {"id": user_id, "search": search}

    async def create(self, payload: CreateUser) -> dict[str, object]:
        """Create a user from the validated request payload."""
        return {"name": payload.name, "age": payload.age}


@Controller("/users", tags=["users"])
class UserController:
    def __init__(self, users: UserService) -> None:
        self._users = users

    @Get("/{user_id}", summary="Get one user")
    async def get_user(
        self,
        user_id: Annotated[int, Param()],
        search: Annotated[str | None, Query()] = None,
    ) -> dict[str, object]:
        """Return one user by path identifier."""
        return await self._users.get(user_id, search)

    @Post("/")
    async def create_user(
        self,
        payload: Annotated[CreateUser, Body()],
    ) -> dict[str, object]:
        """Create a user from a JSON dataclass body."""
        return await self._users.create(payload)


@Module(controllers=[UserController], providers=[UserService])
class AppModule:
    """Compose the web application."""


app = ASGIAdapter(Application.create(AppModule, title="Users API", version="1.0"))
```

Controllers are registered in `Module.controllers`; they are instantiated through DI and may inject providers owned by that module or exported from imported modules. Decorators `@Get`, `@Post`, `@Put`, `@Patch`, `@Delete`, and `@HttpCode` declare routes and status codes. `Param`, `Query`, `Header`, and `Body` use `Annotated`. Path names can be inferred from the handler parameter; unmarked non-path values are query parameters. JSON bodies support dataclasses and basic scalar conversion. Pydantic is not currently built in.

## Guards, interceptors, and filters

Use `@UseGuards(...)` on a controller or route method. Guards implement `can_activate(request)` and can raise `HTTPException` or return `False` to reject a request. `@UseInterceptors(...)` wraps a handler with `intercept(request, next_handler)`. `@UseFilters(...)` attaches exception filters; `@Catch(...)` declares which exception classes a filter handles. Register these classes as providers in their owning module.

Middleware implements `handle(request, next_handler)` and is registered on the adapter:

```python
app.use(LoggingMiddleware)
```

Request handling follows this order: middleware, route matching, guards, interceptors, parameter binding/conversion, controller method, response conversion, and exception filtering around route execution.

## OpenAPI and interactive docs

By default the adapter exposes:

- `/openapi.json` — generated OpenAPI 3.1 document.
- `/docs` — Swagger UI.
- `/redoc` — ReDoc.

The generator uses route metadata, parameter markers, dataclass bodies, return annotations, `@ApiResponse`, and `@ApiBearerAuth`. Override or disable documentation URLs when creating the adapter:

```python
app = ASGIAdapter(
    Application.create(AppModule),
    docs_url="/api/swagger",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)
```

Swagger UI and ReDoc load pinned browser assets from public CDNs. The JSON document endpoint is served locally; deployments without external browser access can disable the UI pages.

## Run the modular CRUD example

The complete example in [`examples/modular_api`](../../examples/modular_api/) follows a feature-oriented layout inspired by NestJS while using ordinary Python packages:

```text
modular_api/
├── main.py
├── app_module.py
├── persistence/
│   ├── persistence_module.py
│   └── repositories/user_repository.py
└── users/
    ├── users_module.py
    ├── users_controller.py
    ├── users_service.py
    ├── dto/
    └── entities/
```

`UsersController` gets `UsersService` through constructor injection. `UsersService` gets `UserRepository`; `UsersModule` imports `PersistenceModule`, which exports that repository. DTOs define the create and replace request shapes, and the entity defines the returned user. The in-memory store resets when the process restarts; use it to learn the module and controller contracts, not as persistent production storage.

Install the workspace and the optional server extra, then run the ASGI app from the repository root:

```bash
uv sync --all-packages --group dev
uv pip install -e 'packages/aether[server]'
uv run uvicorn examples.modular_api.main:app --reload
```

The example supports create, list, read, replace, partial update (`PATCH`), and delete operations:

```bash
curl -X POST http://127.0.0.1:8000/users \
  -H 'content-type: application/json' \
  -d '{"name":"Ada","email":"ada@example.test"}'
curl http://127.0.0.1:8000/users
curl http://127.0.0.1:8000/users/1
curl -X PUT http://127.0.0.1:8000/users/1 \
  -H 'content-type: application/json' \
  -d '{"name":"Ada Lovelace","email":"ada@example.test"}'
curl -X PATCH http://127.0.0.1:8000/users/1 \
  -H 'content-type: application/json' \
  -d '{"name":"Augusta Ada King"}'
curl -X DELETE http://127.0.0.1:8000/users/1
```

For end-to-end testing without starting a network server, use `TestApplication.create_http_client()` or `TestHttpClient` from `aether-testing`.

The API reference is available at `/docs`, `/redoc`, and `/openapi.json`. `HEAD` requests match `GET` routes and suppress the body while retaining its content length; `204` and `304` responses omit the body and content-length header.
