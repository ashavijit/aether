<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Aether repository structure and feature plan

This document defines Aether's modular monorepo layout, feature sequence, and modern Python writing guide. Each capability is an independently buildable distribution with a `src` layout; the root project coordinates development, shared tooling, and examples.

## Repository structure

Use a monorepo with independently installable packages. Keep package boundaries real: each package has its own metadata and dependencies, while the root project provides shared development tooling and workspace configuration. The public `aether` facade offers a convenient import surface over the lower-level packages.

```text
aether/
├── AGENTS.md
├── BUILD_PLAN.md
├── STRUCTURE_AND_FEATURES.md
├── idea.raw.md
├── pyproject.toml
├── README.md
├── LICENSE
├── CHANGELOG.md
├── CONTRIBUTING.md
├── packages/
│   ├── aether/                      # public facade distribution
│   │   ├── pyproject.toml
│   │   └── src/aether/
│   │       ├── __init__.py          # curated stable re-exports
│   │       └── py.typed
│   ├── core/
│   │   ├── pyproject.toml
│   │   └── src/aether_core/
│   │       ├── __init__.py
│   │       ├── application/
│   │       ├── modules/
│   │       ├── metadata/
│   │       ├── lifecycle/
│   │       ├── plugins/
│   │       └── exceptions/
│   ├── di/
│   │   ├── pyproject.toml
│   │   └── src/aether_di/
│   │       ├── __init__.py
│   │       ├── container.py
│   │       ├── resolver.py
│   │       ├── providers.py
│   │       ├── scopes.py
│   │       ├── tokens.py
│   │       └── graph.py
│   ├── http/                       # optional ASGI capability
│   │   ├── pyproject.toml
│   │   └── src/aether_http/
│   │       ├── __init__.py
│   │       ├── controllers/
│   │       ├── routing/
│   │       ├── middleware/
│   │       ├── guards/
│   │       ├── interceptors/
│   │       ├── filters/
│   │       ├── requests/
│   │       └── responses/
│   ├── config/
│   │   ├── pyproject.toml
│   │   └── src/aether_config/
│   ├── events/
│   │   ├── pyproject.toml
│   │   └── src/aether_events/
│   ├── cli/
│   │   ├── pyproject.toml
│   │   └── src/aether_cli/
│   ├── testing/
│   │   ├── pyproject.toml
│   │   └── src/aether_testing/
│   └── integrations/
│       ├── sqlalchemy/
│       │   ├── pyproject.toml
│       │   └── src/aether_sqlalchemy/
│       ├── postgres/
│       └── redis/
├── tests/
│   ├── core/
│   ├── di/
│   ├── http/
│   ├── integration/
│   └── architecture/
├── examples/
│   ├── hello_world/
│   └── modular_api/
├── benchmarks/
├── docs/
│   ├── architecture/
│   ├── guides/
│   ├── reference/
│   └── decisions/
└── scripts/                         # maintenance and release helpers
```

### Layout rules

- Every distribution under `packages/` has its own `pyproject.toml`, `src/<import_package>/`, package README when needed, and build configuration. Use a root workspace (for example, uv workspaces) to develop them together.
- Use `src` packaging so tests do not accidentally import the working tree instead of the installed package.
- Keep public imports in `packages/aether/src/aether/__init__.py` small and deliberate. Internal code imports from its owning distribution, never back through the facade.
- Keep code grouped by technical capability (`di`, `http`, `config`), while application examples are grouped by business feature. Do not create a package for every class or pre-create empty feature folders.
- Keep HTTP, CLI, and third-party adapters in separate distributions. Core installs must work without ASGI, Pydantic, database, or CLI dependencies. The facade may expose extras such as `aether[http]` that install the corresponding distribution.
- Keep shared tests at the repository root and organize them by distribution and test level. Prefer behavior tests over tests that merely mirror private file layout. Package-specific tests can live beside a package when isolated publishing requires them.
- Put design rationale and hard-to-reverse choices in `docs/decisions/`. Keep tutorials in `docs/guides/` and generated/API details in `docs/reference/`.
- Keep integrations as individual distributions under `packages/integrations/`; do not install their vendor dependencies from core or the facade by default.
- Configure workspace-wide lint, format, and type-check tools in the root `pyproject.toml`; keep package build metadata and runtime dependencies in each package's `pyproject.toml`.

## Feature list and delivery order

### Foundation: first working core

- `Application` construction, explicit start/close, and a documented state machine.
- Declarative module metadata and deterministic module graph construction.
- Module imports, exports, and private provider visibility.
- Dependency injection with constructor types, explicit tokens, class/value/factory/alias providers.
- Singleton and transient scopes, followed by request scope when request context exists.
- Circular dependency diagnostics, startup validation, async factories, and deterministic disposal.
- Lifecycle hooks, startup rollback, graceful shutdown, and bounded shutdown time.
- Core exceptions with dependency paths and actionable remediation.

**Foundation exit:** run a non-HTTP application, resolve providers across module boundaries, validate invalid graphs before serving, and close resources predictably.

### HTTP capability: first transport

- Optional `aether-http` distribution with an ASGI lifespan adapter; it needs no server package to define the ASGI interface.
- Optional server extra (Uvicorn) for running the ASGI application as a network service.
- Controller registration, route metadata, and routing.
- Class-based controllers and route registration.
- Typed path/query/header/body binding with explicit markers for ambiguous inputs.
- Request-scoped DI context.
- A fixed and documented middleware/guard/interceptor/handler/error pipeline.
- Response conversion and optional Pydantic validation adapter.
- OpenAPI 3.1 generation, Swagger UI at `/docs`, and ReDoc at `/redoc`.
- Python 3.12 language-server paths for every `src` package through root project configuration.

**HTTP exit:** demonstrate routing, parameter binding, validation, error handling, middleware, and request scope in an example application.

### Developer essentials: after core contracts stabilize

- Typed configuration with environment overrides and startup validation.
- In-process asynchronous event bus with explicit delivery and failure semantics.
- Test application, provider overrides, fake integrations, and HTTP test client.
- CLI commands for project creation, development server, component generation, and architecture inspection.
- Inspection output for module graph, provider graph, and routes.

**Developer essentials exit:** generated projects use documented APIs; tests can override dependencies without global mutation; inspect commands match runtime metadata.

### Optional integrations: independently installable when justified

- SQLAlchemy and database lifecycle adapters.
- PostgreSQL and Redis adapters where direct integrations are needed.
- Logging, metrics, and tracing adapters.
- Authentication helpers and OpenAPI extensions.

Each integration must declare optional dependencies, compatible Aether versions, resource ownership, and failure behavior. Prefer a protocol/adapter contract over framework core knowing a vendor SDK.

### Later capabilities: explicitly deferred

- Distributed event transports and messaging.
- Background jobs and scheduling.
- WebSockets, microservice transports, and distributed transactions.
- Built-in caching, rate limiting, and advanced authorization.
- Native extensions or performance-specific alternate runtimes.

These need separate design proposals covering delivery guarantees, retries, idempotency, resource ownership, and operational behavior before implementation.

## Package boundaries and dependency direction

```text
                    aether (public facade)
                    /       |       \
                 core      di       http (optional)
                   |         ^       /
                   └─────────┴──────┘

       config / events / cli / testing (separate distributions)
                         ↑
             optional integration adapters
```

Treat this as allowed dependency direction, not a requirement to make every package depend on every other package:

- `aether-di` is a generic container and does not import `aether-core` or HTTP.
- `aether-core` owns app composition, module metadata, and lifecycle. It may depend on DI, but never on HTTP or vendor integrations.
- `aether-http` adapts core and DI to ASGI. Core never imports HTTP.
- `aether-config` and `aether-events` depend only on contracts they use; avoid adding dependencies between them by default.
- `aether-cli` is an end-user tool and may depend on the facade and selected capability packages.
- `aether-testing` may depend on public runtime APIs to assemble tests; runtime distributions must not depend on testing.
- `aether` re-exports commonly used public symbols and defines convenience extras. Implementation distributions must not import back through the facade.
- Integrations depend on the narrow public extension contracts and their vendor library; framework core must not depend on integrations.

## Modern Python code writing guide

### Project and package configuration

- Use Python 3.12+ initially. Set `requires-python` for every distribution and declare runtime dependencies only where imported at runtime.
- Keep a root workspace `pyproject.toml` for workspace membership and shared development tools. Each distribution owns its own `pyproject.toml`, version, build metadata, dependencies, and optional extras.
- Include `py.typed` in every typed distribution. Add optional facade extras such as `http = ["aether-http"]`; core users should not pull optional transports or vendor libraries.
- Use a single consistent toolchain for formatting, linting, and type checking across all packages. Pin supported tool versions in development configuration, not runtime dependencies.

### Python style and type design

- Use four spaces, one import per line when it improves clarity, and the standard library / third-party / local import grouping. Run Ruff formatting and lint checks rather than hand-maintaining style differences.
- Use `from __future__ import annotations` in package modules. Annotate public functions, methods, attributes, and return values. Prefer built-in generics (`list[str]`, `dict[str, Provider]`) and unions (`str | None`).
- Use `Protocol` for structural extension points, `TypeVar` or Python 3.12 generic syntax for reusable typed APIs, and `Annotated` for injection or HTTP binding metadata. Keep `Any` at framework boundaries and explain its use.
- Use frozen, slotted dataclasses for small immutable metadata/value records when suitable. Use regular classes for stateful services, containers, and lifecycle-managed objects.
- Prefer composition and explicit constructor dependencies. Avoid deep base-class hierarchies, service locators, implicit singletons, and broad `object`/`Any` annotations.
- Use specific exception types with useful context. Preserve the original exception with `raise ... from error` when translating failures.
- Use `pathlib.Path`, context managers, and standard library abstractions. Do not invent wrappers around standard primitives without a framework-specific benefit.

### Async, lifecycle, and runtime behavior

- Use `async def` for I/O and lifecycle hooks. Mark sync-only functions as synchronous; do not silently run blocking code in the event loop.
- Do not call `asyncio.run()` inside library code. Let the executable/server boundary own the event loop.
- Use `AsyncExitStack` or an equivalent explicit owner for async cleanup. Support cancellation and partial startup failure, and avoid swallowing `CancelledError`.
- Do not perform reflection per request. Compile annotations and metadata once during bootstrap, then execute prepared call plans.
- Keep public behavior deterministic: document ordering, scope lifetime, error conversion, retries, and resource ownership.

### Readability and API shape

- Keep functions focused; use guard clauses and descriptive names. Extract a helper when it gives a concept a clear name, not merely to shorten a function.
- Prefer explicit public APIs over clever magic. Avoid decorators that do work at import time and metaprogramming that obscures control flow.
- Keep `__init__.py` files small. Re-export intentional public names only; use explicit imports and `__all__` where it clarifies the contract.
- Use docstrings for public classes and APIs; explain invariants and non-obvious decisions in comments. Avoid comments that simply restate code.
- Write examples using valid multiline Python and realistic type signatures. Never leave a code snippet with flattened imports or missing whitespace.
- Keep the public API stable and small. Internal modules may change; public exports and behavior require docs and compatibility review.

### Tests and maintenance

- Use `unittest.IsolatedAsyncioTestCase` consistently for dependency-free async tests. Test behavior, boundaries, failures, and resource cleanup.
- Keep unit tests fast and independent from network services. Test integrations with fakes or opt-in integration markers.
- Add architecture checks that enforce dependency direction between distributions. Test package installation/extras separately in CI.
- Add a test with each behavior change and update docs/examples. Do not assert private implementation details unless protecting a deliberate invariant.

Do not choose exact third-party runtime dependencies or expose their types in public APIs until the relevant feature phase is designed.
