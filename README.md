<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Aether

Aether is a modular, async-first, Nest-inspired Python application framework. Its foundation is explicit module composition, constructor dependency injection, and deterministic application lifecycle management, with zero `typing.Any` in framework code.

The repository is a Python workspace. Packages are independently buildable under `packages/`; the `aether` package is the public facade. Optional packages provide ASGI HTTP, typed configuration, CLI commands, and E2E testing helpers.

## Status

Core modules (`@Module`, `@Global`), constructor DI, lifecycle protocols (`OnModuleInit`, `OnModuleDestroy`, `OnApplicationBootstrap`, `OnApplicationShutdown`), typed configuration, and modular CLI commands (`new`, `generate`/`g`, `inspect`, `config-check`, `prod`, `lock`, `install`, `dev`, `start`) are implemented. The optional HTTP package provides controller routing (`@Get`, `@Post`, `@Put`, `@Patch`, `@Delete`, `@HttpCode`), parameter binding, guards, interceptors, middleware, exception filters, OpenAPI 3.1, Swagger UI, and ReDoc. `aether-testing` provides `TestApplication` and `TestHttpClient` for in-process E2E testing.

Python's `asyncio` is part of the standard library and does not need separate installation. An ASGI server such as Uvicorn is optional and can be installed with the `server` extra.

## Development

Python 3.12+ is required. With [uv](https://docs.astral.sh/uv/), install the workspace and development tools with:

```bash
uv sync --all-packages --all-extras --group dev
```

Run the local check script (formatting, linting, typing when installed, plus unit, architecture, and E2E tests):

```bash
python3 scripts/check.py
```

## Documentation

- [Public API Reference](docs/reference/public-api.md)
- [Core and DI Guide](docs/guides/core.md)
- [HTTP and OpenAPI Guide](docs/guides/http.md)
- [Ecosystem, Pipes, Events, Jobs & WebSockets](docs/guides/ecosystem.md)
- [Configuration and CLI Guide](docs/guides/configuration-and-cli.md)
- [Editor Setup](docs/guides/editor-setup.md)
- See [BUILD_PLAN.md](BUILD_PLAN.md), [STRUCTURE_AND_FEATURES.md](STRUCTURE_AND_FEATURES.md), and [AGENTS.md](AGENTS.md) before making framework changes.

## Community & Open Source

- [Contributing Guide](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security Policy](SECURITY.md)
- [License (MIT)](LICENSE)
