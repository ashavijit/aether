<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Aether

Aether is a modular, async-first Python application framework. Its foundation is explicit module composition, constructor dependency injection, and deterministic application lifecycle management.

The repository is a Python workspace. Packages are independently buildable under `packages/`; the `aether` package is the convenient public facade. Optional packages provide ASGI HTTP, typed configuration, CLI commands, and testing helpers.

## Status

Core modules, dependency injection, lifecycle management, typed configuration, and initial CLI commands are implemented. The optional HTTP package provides controller routing, request binding, OpenAPI, Swagger UI, and ReDoc. The CRUD example demonstrates feature modules, DTOs, service injection, and a repository boundary; persistent database adapters remain planned.

Python's `asyncio` is part of the standard library and does not need separate installation. An ASGI server such as Uvicorn is optional and can be installed with the `server` extra.

## Development

Python 3.12+ is required. With [uv](https://docs.astral.sh/uv/), install the workspace and development tools with:

```bash
uv sync --all-packages --group dev
```

See [BUILD_PLAN.md](BUILD_PLAN.md), [STRUCTURE_AND_FEATURES.md](STRUCTURE_AND_FEATURES.md), and [AGENTS.md](AGENTS.md) before making framework changes.

The [HTTP guide](docs/guides/http.md) covers Swagger/OpenAPI and the modular CRUD example. The [configuration and CLI guide](docs/guides/configuration-and-cli.md) describes `aether.config.json`, production locks, and project commands.
