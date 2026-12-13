<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Public API reference

This reference documents the public symbols exported by each Aether distribution. All examples target Python 3.12+ and avoid `typing.Any`.

## `aether` (facade)

`aether` re-exports the core application, module, lifecycle, and DI symbols:

- `Application`, `ApplicationState`, `ApplicationStateError`
- `Module`, `Global`, `ModuleDefinitionError`, `AetherError`
- `OnModuleInit`, `OnModuleDestroy`, `OnApplicationBootstrap`, `OnApplicationShutdown`
- `Injectable`, `Inject`, `Provider`, `Scope`, `Token`
- `CircularDependencyError`, `ContainerClosedError`, `DependencyError`, `DuplicateProviderError`, `ModuleVisibilityError`, `ProviderNotFoundError`, `ScopeError`

## `aether_core`

### `@Module(...)` and `@Global()`

```python
from aether import Global, Injectable, Module


@Injectable()
class ClockService:
    """Provide UTC timestamps."""


@Global()
@Module(providers=[ClockService], exports=[ClockService])
class SharedModule:
    """Expose ClockService to every module without repeated imports."""
```

- `Module(*, imports=(), controllers=(), providers=(), exports=(), global_module=False)` — declarative class decorator attaching `ModuleMetadata`.
- `Global()` — marks a `@Module` class as globally visible.
- `module_metadata(module_class)` — returns `ModuleMetadata` or raises `ModuleDefinitionError`.
- `build_module_graph(root_module)` — validates module imports/cycles and returns `ModuleGraph`.

### `Application`

```python
app = Application.create(AppModule, title="Users API", version="1.0.0", shutdown_timeout=10.0)
await app.start()
try:
    service = await app.resolve(UserService)
finally:
    await app.close()
```

- `Application.create(root_module, *, title=None, version=None, shutdown_timeout=10.0) -> Application`
- `await app.start() -> None` — validates module graph, validates DI bindings, instantiates singletons, and runs `on_module_init`, `on_application_bootstrap`, `on_application_ready`.
- `await app.resolve(token) -> T` — resolves a singleton or transient provider while `ApplicationState.RUNNING`.
- `await app.close() -> None` — idempotent shutdown running `on_application_shutdown` and `on_module_destroy` in reverse dependency order, then closing container resources.

### Lifecycle protocols

Providers may implement any subset of:

- `OnModuleInit`: `async def on_module_init(self) -> None`
- `OnApplicationBootstrap`: `async def on_application_bootstrap(self) -> None`
- `OnModuleDestroy`: `async def on_module_destroy(self) -> None`
- `OnApplicationShutdown`: `async def on_application_shutdown(self) -> None`

## `aether_di`

- `Injectable(*, scope: Scope | str = Scope.SINGLETON)` — attaches default `Scope` (`SINGLETON`, `REQUEST`, `TRANSIENT`).
- `Token[T](name: str)` — typed non-class injection token.
- `Inject(token: object)` — `Annotated[ProtocolType, Inject(TOKEN)]` marker for explicit token injection.
- `Provider(*, provide, use_class=None, use_factory=None, use_value=..., use_existing=..., inject=(), scope=None)` — class, factory, value, or alias provider declaration.

## `aether_http`

### Controllers, routes, and status codes

```python
from typing import Annotated

from aether_http import ApiResponse, Body, Controller, Delete, Get, HttpCode, Param, Patch, Post, Put


@Controller("/users", tags=["users"])
class UsersController:
    @Get("/")
    async def list_users(self) -> list[dict[str, object]]:
        return []

    @Get("/{user_id}")
    @ApiResponse(404, description="User not found")
    async def get_user(self, user_id: Annotated[int, Param()]) -> dict[str, object]:
        return {"id": user_id}

    @Post("/")
    async def create_user(self, payload: Annotated[dict[str, object], Body()]) -> dict[str, object]:
        return payload

    @Patch("/{user_id}")
    @HttpCode(200)
    async def patch_user(self, user_id: Annotated[int, Param()]) -> dict[str, object]:
        return {"id": user_id}

    @Delete("/{user_id}")
    async def delete_user(self, user_id: Annotated[int, Param()]) -> None:
        return None
```

- Route decorators: `@Get`, `@Post` (default 201), `@Put`, `@Patch`, `@Delete` (default 204).
- `@HttpCode(status_code: int)` — overrides the route's default HTTP success status code.
- Parameter markers via `Annotated[T, ...]`: `Param()`, `Query()`, `Header()`, `Body()`, or `Request`.
- Pipeline decorators: `@UseGuards(...)`, `@UseInterceptors(...)`, `@UseFilters(...)`, `@Catch(...)`, `@Middleware()`.
- OpenAPI decorators: `@ApiResponse(status_code, *, description="Response", model=None)`, `@ApiBearerAuth(scheme_name="bearerAuth")`.
- `ASGIAdapter(application, *, title=None, version=None, description="", docs_url="/docs", redoc_url="/redoc", openapi_url="/openapi.json")`.
- `JSONResponse(content, *, status_code=200, headers=())`, `TextResponse(content, *, status_code=200, media_type="text/plain; charset=utf-8", headers=())`, `Response(body=b"", status_code=200, headers=())`.
- `HTTPException(status_code, detail="")`, `RequestValidationError(detail)`.

## `aether_config`

- `Settings.load(*, file, env_prefix, environ=None) -> SettingsT` — loads a dataclass settings schema from JSON and applies `<PREFIX>__NESTED__KEY` environment overrides.
- `ProjectConfig.load(...)` — CLI project configuration (`application`, `environment`, `server: ServerSettings`).

## `aether_testing`

```python
from aether_testing import TestApplication

async with TestApplication(AppModule, title="Test API") as test_app:
    client = test_app.create_http_client()
    response = await client.get("/users")
    assert response.status_code == 200
```

- `TestApplication(root_module, *, title=None, version=None, shutdown_timeout=10.0)`
  - `.override(token, provider, *, module=None)` / `.override_value(token, value, *, module=None)`
  - `await .resolve(token)`
  - `.create_http_client(*, openapi_url="/openapi.json", docs_url="/docs", redoc_url="/redoc") -> TestHttpClient`
- `TestHttpClient(asgi_app)` — supports `async with TestHttpClient(app) as client:` (ASGI lifespan) and `.get()`, `.post()`, `.put()`, `.patch()`, `.delete()`, `.head()`, `.options()`, `.request()`, returning `TestResponse(status_code, body, headers)` with `.text` and `.json()`.

## `aether_cli`

Entry points: `aether ...` or `python -m aether_cli ...`.

- `aether new <name>` — scaffolds a modular application with `app_module.py`, `app_controller.py`, `app_service.py`, `main.py`, `tests/test_app_e2e.py`, `aether.config.json`, `pyproject.toml`.
- `aether generate|g <module|controller|service|middleware|guard|interceptor|filter|pipe|gateway|resource> <name>` — generates components or a full Nest-style feature package (`resource`).
- `aether inspect <modules|providers|routes>` — inspects compiled metadata without starting providers.
- `aether config-check` — validates `aether.config.json`.
- `aether prod [--app TARGET] [--host HOST] [--port PORT] [--workers N]` — writes production `aether.config.json` and generates `aether.lock`.
- `aether lock` — generates `aether.lock` from `aether.config.json` and `uv.lock`.
- `aether install [--from-lock]` — installs locked dependencies (`uv sync --locked` or exact `name==version` pins from `aether.lock`).
- `aether dev` / `aether start` — runs Uvicorn (with `aether start` enforcing `environment="production"` and `aether.lock` verification).

## Additional Ecosystem Packages

- `aether_events`: `EventBus`, `@OnEvent`, `MessageBus`, `@MessagePattern`, `EventsModule.for_root(listeners=[...])`.
- `aether_jobs`: `SchedulerService`, `@Interval`, `ScheduleModule.for_root(jobs=[...])`.
- `aether_database`: `DatabaseAdapter`, `SqliteDatabase`, `DatabaseModule.for_root()` / `for_root_async()`.
- `aether_redis`: `CacheStore`, `InMemoryCacheStore`, `RedisModule.for_root()` / `for_root_async()`.
- `aether_http` extras: `DynamicModule`, `@SetMetadata`, `Reflector`, `ExecutionContext`, `ValidationPipe` (supporting Pydantic `model_validate`), `ParseIntPipe`, `ParseBoolPipe`, `DefaultValuePipe`, `@UsePipes`, `CORSMiddleware`, `RedirectResponse`, `ASGIAdapter.set_global_prefix()`, `HealthCheckService`, `HealthIndicator`, `BadRequestException`, `UnauthorizedException`, `ForbiddenException`, `NotFoundException`, `ConflictException`, `InternalServerErrorException`, `@WebSocketGateway`, `@SubscribeMessage`, `WebSocketSession`.
