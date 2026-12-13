<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

<div align="center">

<img src="docs/assets/aether-logo.svg" alt="Aether Logo" width="132" height="132" />

# Aether

**A modular, async-first, Nest-inspired Python 3.12+ application framework.**

[![CI](https://img.shields.io/github/actions/workflow/status/ashavijit/aether/ci.yml?branch=main&style=flat-square&logo=githubactions&label=CI)](https://github.com/ashavijit/aether/actions)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Typing](https://img.shields.io/badge/typing.Any-Zero-10B981?style=flat-square)](tests/architecture/test_public_metadata.py)
[![Coverage](https://img.shields.io/badge/Branch%20Coverage-90%25%2B-22C55E?style=flat-square)](#development)
[![Code style: Ruff](https://img.shields.io/badge/Code%20Style-Ruff-D7FF64?style=flat-square&logo=ruff&logoColor=black)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)

[Public API](docs/reference/public-api.md) · [Core & DI](docs/guides/core.md) · [HTTP & OpenAPI](docs/guides/http.md) · [Ecosystem](docs/guides/ecosystem.md) · [CLI & Config](docs/guides/configuration-and-cli.md)

</div>

---

## ✨ Why Aether?

Aether brings **NestJS-style modular architecture** to modern **Python 3.12+** without `typing.Any`, without import-time side effects, and without locking your core domain to HTTP:

- **🧩 Explicit Module Graph**: `@Module`, `@Global`, `DynamicModule` (`for_root` / `for_root_async`), strict export visibility, and upfront cycle detection.
- **💉 Constructor DI**: `@Injectable`, `Scope.SINGLETON` / `REQUEST` / `TRANSIENT`, `Token[T]`, `Annotated[Proto, Inject(TOKEN)]`, and captive-dependency checks.
- **🔄 Deterministic Lifecycle**: `OnModuleInit`, `OnApplicationBootstrap`, `OnModuleDestroy`, `OnApplicationShutdown`, `AsyncExitStack` teardown, and startup rollback.
- **🌐 Optional ASGI HTTP**: `@Controller`, `@Get`/`@Post`/`@Put`/`@Patch`/`@Delete`, `@HttpCode`, `@ResponseHeader`, `ValidationPipe` (with Pydantic `model_validate`), `@UseGuards`, `@UseInterceptors`, `@UseFilters`, `CORSMiddleware`, `StreamingResponse`, `SSEResponse`, `@WebSocketGateway`, and OpenAPI 3.1 (`/docs`, `/redoc`).
- **⚡ Ecosystem & CLI**: `aether-events`, `aether-jobs` (`@Interval`, `@Cron`), `aether-database`, `aether-redis`, `aether-testing` (`TestApplication`, `TestHttpClient`), and a full CLI (`new`, `g`, `prod`, `lock`, `install`, `doctor`, `test`, `build`).

---

## 🚀 Quick Start

```python
from typing import Annotated

from aether import Application, Injectable, Module
from aether_http import ASGIAdapter, Body, Controller, Get, Param, Post


@Injectable()
class UsersService:
    """Manage in-memory users."""

    def __init__(self) -> None:
        self._users: dict[int, str] = {}

    def get(self, user_id: int) -> dict[str, object]:
        return {"id": user_id, "name": self._users.get(user_id, "unknown")}

    def create(self, name: str) -> dict[str, object]:
        uid = len(self._users) + 1
        self._users[uid] = name
        return {"id": uid, "name": name}


@Controller("/users", tags=["users"])
class UsersController:
    """Expose user HTTP endpoints."""

    def __init__(self, users: UsersService) -> None:
        self._users = users

    @Get("/{user_id}")
    async def get_user(self, user_id: Annotated[int, Param()]) -> dict[str, object]:
        return self._users.get(user_id)

    @Post("/")
    async def create_user(self, name: Annotated[str, Body()]) -> dict[str, object]:
        return self._users.create(name)


@Module(controllers=[UsersController], providers=[UsersService])
class AppModule:
    """Root application module."""


app = ASGIAdapter(Application.create(AppModule, title="Users API", version="0.1.0"))
```

Run with Uvicorn:

```bash
uv run aether dev
```

---

## 📦 Workspace Packages

| Package | Distribution | Purpose |
| :--- | :--- | :--- |
| `packages/aether` | `aether` | Public facade & optional extras (`http`, `server`, `cli`, `testing`, `events`, `jobs`, `database`, `redis`, `all`) |
| `packages/core` | `aether-core` | `@Module`, `@Global`, `DynamicModule`, `@SetMetadata`, `Reflector`, `Application`, lifecycle |
| `packages/di` | `aether-di` | Constructor DI container, scopes, `Token`, `Provider`, cycle/captive validation |
| `packages/http` | `aether-http` | ASGI adapter, controllers, pipes, guards, interceptors, filters, OpenAPI, WebSockets, SSE |
| `packages/config` | `aether-config` | Typed JSON `Settings` + prefixed environment overrides |
| `packages/cli` | `aether-cli` | `new`, `g` (`resource`, `module`, `controller`, `service`, `pipe`, `gateway`, ...), `prod`, `lock`, `install`, `doctor`, `test`, `build` |
| `packages/testing` | `aether-testing` | `TestApplication` overrides & in-process `TestHttpClient` / `TestWebSocketSession` |
| `packages/events` | `aether-events` | In-process `EventBus` (`@OnEvent`) and `MessageBus` (`@MessagePattern`) |
| `packages/jobs` | `aether-jobs` | `SchedulerService` with `@Interval` and 5-field `@Cron` |
| `packages/integrations/database` | `aether-database` | `DatabaseAdapter` contract and async `SqliteDatabase` |
| `packages/integrations/redis` | `aether-redis` | `CacheStore` contract and `InMemoryCacheStore` with TTL |

---

## 🛠️ CLI Commands

```bash
aether new my-api                 # Scaffold a modular Nest-like project
aether g resource orders          # Generate module, controller, service, DTOs & entity
aether inspect routes             # Inspect compiled routes without starting providers
aether prod --app pkg.main:app    # Generate production aether.config.json & aether.lock
aether install --from-lock        # Install exact pinned versions from aether.lock
aether doctor                     # Validate Python, tools, config, lock, and module graph
aether test --coverage            # Run unittest discovery with branch coverage
aether build                      # Build workspace distributions
```

---

## 🧪 Development

Python **3.12+** and [uv](https://docs.astral.sh/uv/) are recommended:

```bash
uv sync --all-packages --all-extras --group dev
python3 scripts/check.py
```

Run the micro-benchmark:

```bash
python3 benchmarks/di_and_http_bench.py --smoke
```

---

## 📚 Documentation

- [Public API Reference](docs/reference/public-api.md)
- [Core & DI Guide](docs/guides/core.md)
- [HTTP & OpenAPI Guide](docs/guides/http.md)
- [Ecosystem, Pipes, Events, Jobs & WebSockets](docs/guides/ecosystem.md)
- [Configuration & CLI Guide](docs/guides/configuration-and-cli.md)
- [Editor Setup](docs/guides/editor-setup.md)
- [Architecture Decisions](docs/decisions/) · [Build Plan](BUILD_PLAN.md) · [Structure & Features](STRUCTURE_AND_FEATURES.md)

---

## 🤝 Community & License

- [Contributing Guide](CONTRIBUTING.md)
- [Contributors](CONTRIBUTORS.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security Policy](SECURITY.md)
- Licensed under the [MIT License](LICENSE).
