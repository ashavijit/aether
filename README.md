<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.1 -->

<div align="center">

<img src="docs/assets/aether-logo.svg" alt="Aether Monochrome Logo" width="128" height="128" />

# Aether

**A modular, async-first, Nest-inspired Python 3.12+ application framework.**

[![CI](https://img.shields.io/github/actions/workflow/status/ashavijit/aether/ci.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=CI&color=18181B)](https://github.com/ashavijit/aether/actions)
[![Python](https://img.shields.io/badge/Python-3.12%2B-18181B?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Typing](https://img.shields.io/badge/typing.Any-Zero-18181B?style=flat-square)](tests/architecture/test_public_metadata.py)
[![Coverage](https://img.shields.io/badge/Branch%20Coverage-90%25%2B-18181B?style=flat-square)](#development)
[![Code style: Ruff](https://img.shields.io/badge/Style-Ruff%20%2B%20mypy%20strict-18181B?style=flat-square&logo=ruff&logoColor=white)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-18181B?style=flat-square)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/aether-framework?style=flat-square&color=18181B)](https://pypi.org/project/aether-framework/)

[Public API](docs/reference/public-api.md) · [Core & DI](docs/guides/core.md) · [HTTP & OpenAPI](docs/guides/http.md) · [Ecosystem](docs/guides/ecosystem.md) · [CLI & Config](docs/guides/configuration-and-cli.md)

</div>

---

## ✨ Highlights

Aether brings **NestJS-style modular architecture** to modern **Python 3.12+** with **zero `typing.Any`**, strict `mypy`, no import-time side effects, and **90%+ branch coverage**:

- **🧩 Module Graph**: `@Module`, `@Global`, `DynamicModule` (`for_root` / `for_root_async`), `@SetMetadata` + `Reflector`, strict export visibility, and upfront cycle checks.
- **💉 Constructor DI**: `@Injectable`, `Scope.SINGLETON` / `REQUEST` / `TRANSIENT`, `Token[T]`, `Annotated[Proto, Inject(TOKEN)]`, and captive-dependency validation.
- **🔄 Lifecycle Management**: `OnModuleInit`, `OnApplicationBootstrap`, `OnModuleDestroy`, `OnApplicationShutdown`, `AsyncExitStack` teardown, and startup rollback.
- **🌐 ASGI HTTP & Transports**: `@Controller`, `@Get`/`@Post`/`@Put`/`@Patch`/`@Delete`, `@HttpCode`, `@ResponseHeader`, `Cookies`, multi-value `Query` lists, `ValidationPipe` (with Pydantic `model_validate`), `@UseGuards`, `@UseInterceptors` (`TimeoutInterceptor`, `CacheInterceptor`), `@UseFilters`, `RateLimitGuard`, `CORSMiddleware`, `CompressionMiddleware`, `RequestIdMiddleware`, `LoggingMiddleware`, `StaticFilesMiddleware`, `StreamingResponse`, `SSEResponse`, `@WebSocketGateway`, `HealthCheckService`, and OpenAPI 3.1 (`/docs`, `/redoc`).
- **⚡ Events, Jobs & Integrations**: `aether-events` (`@OnEvent`, `@MessagePattern`), `aether-jobs` (`@Interval`, `@Cron`), `aether-database` (`SqliteDatabase`), `aether-redis` (`InMemoryCacheStore`), and `aether-testing` (`TestApplication`, `TestHttpClient`, `TestWebSocketSession`).

---

## 🏛️ Architecture

```mermaid
flowchart TD
    A["aether (Public Facade)"] --> B["aether-core (Modules, Lifecycle, Reflection)"]
    A --> C["aether-di (Container, Scopes, Tokens)"]
    B --> C
    D["aether-http (ASGI, Pipes, Guards, WS, SSE)"] --> B
    D --> C
    E["aether-events / aether-jobs"] --> B
    F["aether-database / aether-redis"] --> B
    F --> C
    G["aether-cli / aether-testing"] --> A
```

---

## 🚀 Quick Start

Install the single consolidated package from PyPI:

```bash
pip install aether-framework
# Optional ASGI server extra (includes uvicorn):
pip install "aether-framework[server]"
```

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


app = ASGIAdapter(Application.create(AppModule, title="Users API", version="0.2.0"))
```

Run the complete CRUD + Streaming + SSE + Health example:

```bash
uv run aether dev
```

---

## 📦 Package Modules

Aether is published to PyPI as a **single package: [`aether-framework`](https://pypi.org/project/aether-framework/)**, which bundles all 11 Python modules below (plus the `aether` CLI).

| Source | Import Module | Purpose |
| :--- | :--- | :--- |
| `packages/aether` | `aether` | Public facade |
| `packages/core` | `aether_core` | `@Module`, `@Global`, `DynamicModule`, `@SetMetadata`, `Reflector`, `Application`, lifecycle |
| `packages/di` | `aether_di` | Constructor DI container, scopes, `Token`, `Provider`, cycle/captive validation |
| `packages/http` | `aether_http` | ASGI adapter, controllers, pipes, guards, interceptors, filters, rate limit, OpenAPI, WS, SSE |
| `packages/config` | `aether_config` | Typed JSON `Settings` + prefixed environment overrides |
| `packages/cli` | `aether_cli` | `new`, `g`, `inspect`, `prod`, `lock`, `install`, `doctor`, `test`, `build`, `info` |
| `packages/testing` | `aether_testing` | `TestApplication` overrides & in-process `TestHttpClient` / `TestWebSocketSession` |
| `packages/events` | `aether_events` | In-process `EventBus` (`@OnEvent`) and `MessageBus` (`@MessagePattern`) |
| `packages/jobs` | `aether_jobs` | `SchedulerService` with `@Interval` and 5-field `@Cron` |
| `packages/integrations/database` | `aether_database` | `DatabaseAdapter` contract and async `SqliteDatabase` |
| `packages/integrations/redis` | `aether_redis` | `CacheStore` contract and `InMemoryCacheStore` with TTL |

---

## 🛠️ CLI Commands

```bash
aether new my-api                 # Scaffold a modular Nest-like project
aether g resource orders          # Generate module, controller, service, DTOs & entity
aether g pipe trim                # Generate a custom PipeTransform (also: guard, interceptor, filter, gateway)
aether inspect routes             # Inspect compiled routes without starting providers
aether prod --app pkg.main:app    # Generate production aether.config.json & aether.lock
aether install --from-lock        # Install exact pinned versions from aether.lock
aether doctor                     # Validate Python, tools, config, lock, and module graph
aether test --coverage            # Run unittest discovery with >= 90% branch coverage
aether build                      # Build workspace distributions
aether info                       # Show Aether CLI and runtime details
```

---

## 🧪 Development

Python **3.12+** and [uv](https://docs.astral.sh/uv/) are recommended:

```bash
uv sync --all-packages --all-extras --group dev
python3 scripts/check.py
```

Run branch coverage and benchmarks:

```bash
uv run coverage run --branch --source=packages -m unittest discover -s tests -t .
uv run coverage report --omit="*/tests/*,*/__pycache__/*" --fail-under=90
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
- [Architecture Decisions](docs/decisions/) · [Benchmark Results](benchmarks/RESULTS.md)

---

## 🤝 Community & License

- [Contributing Guide](CONTRIBUTING.md)
- [Contributors](CONTRIBUTORS.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security Policy](SECURITY.md)
- Licensed under the [MIT License](LICENSE).
