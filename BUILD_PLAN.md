<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Aether implementation and agent guide

This plan turns [`idea.raw.md`](idea.raw.md) into an implementation sequence for Aether: a typed, async-first, modular Python application framework whose core is module composition, dependency injection, and lifecycle management. HTTP is the first transport, not the entire framework.

## Working rules for implementation agents

1. Work one phase at a time and keep each change small enough to review. Read this guide and the relevant architecture notes before changing public APIs.
2. Preserve the dependency direction: `core` and `di` do not import HTTP; transports and integrations depend on public core interfaces. Do not use private cross-package imports.
3. Keep module metadata declarative. Decorators record immutable metadata; they do not instantiate providers, perform I/O, or start runtimes.
4. Compile and validate metadata at application startup. Avoid repeated reflection in request handling.
5. Prefer explicit behavior over magical inference. Use Python annotations when unambiguous; require explicit tokens or parameter markers where they are not.
6. Design lifecycle and ownership with every resource: define who creates it, caches it, closes it, and handles partial startup failure.
7. Keep optional features optional. Importing `aether.core` must not require HTTP, database, CLI, or validation integrations.
8. Add or update focused tests with each behavior change. Keep unit tests independent of network services; use fakes and provider overrides.
9. Document public APIs and errors as they are introduced. Update examples when syntax changes. Do not silently change a public contract.
10. Before adding a dependency, explain its role and whether it is required or optional in the package metadata and documentation.

## Python readability and syntax standards

- Target Python 3.12+ and use `pyproject.toml` as the source for project metadata, tool configuration, and dependency declarations.
- Use four spaces, type annotations on public APIs, descriptive names, and short functions with one responsibility. Prefer `pathlib.Path`, `collections.abc` interfaces, `enum.StrEnum` where appropriate, and built-in generics such as `list[str]`.
- Use `X | None` for optional types. Use `Protocol` for structural interfaces and `dataclass` for simple immutable metadata/value objects; use ordinary classes where identity, behavior, or lifecycle matters.
- Use `Annotated[T, Marker(...)]` for metadata-bearing parameter annotations. Keep runtime inspection behind small internal helpers and handle forward references deliberately.
- Use `async def` for I/O and lifecycle operations. Do not call blocking work directly on the event loop. Do not make `Application.create()` sometimes synchronous and sometimes awaitable.
- Use `contextlib.AsyncExitStack` (or equivalent explicit ownership) for deterministic cleanup, including when startup fails partway through.
- Avoid giant `__init__.py` modules, wildcard imports, hidden global registries, mutable global state, unnecessary inheritance, and abstractions with only one trivial caller.
- Keep comments for reasoning and constraints; use docstrings for public behavior. Format with Ruff, type-check with a selected checker, and keep lint/type-check configuration in `pyproject.toml`.
- Put hover-help docstrings on every public callable and class. Put copyright and version headers on every repository file; keep installable versions canonical per distribution as defined in [`docs/decisions/0002-versioning.md`](docs/decisions/0002-versioning.md).

## Recommended repository layout

Use the canonical modular monorepo layout and package-boundary guidance in [`STRUCTURE_AND_FEATURES.md`](STRUCTURE_AND_FEATURES.md). Each distribution uses its own `src` layout and `pyproject.toml`; the root coordinates workspace tooling. Use normal Python filenames (`app_module.py`, not `app.module.py`).

## Stepwise build plan

Each phase should produce a reviewable artifact, a documented contract, and focused tests. Do not start the next phase until its exit conditions are met.

### 0. Lock the first release boundary

**Decide and document:** supported Python version, package layout, async-only versus sync convenience APIs, module visibility rules, provider token rules, error model, and lifecycle semantics. Create short architecture decision records for choices that would be costly to reverse.

**Initial scope:** application composition, module graph, DI, lifecycle, then a small ASGI HTTP layer. Configuration, events, CLI, test helpers, and integrations follow the core. Defer distributed transports, jobs/scheduling, microservices, and performance extensions.

**Exit:** public terms and the smallest complete demo are agreed; every proposed feature is marked initial, later, or deferred.

### 1. Establish project and quality baseline

Create the root workspace, the `packages/aether` facade, `packages/core` and `packages/di` distributions, and the requested minimal `packages/http` ASGI adapter package. Add shared formatting/lint/type-check configuration, supported Python metadata, a hello-world example, and only the packages needed by the active phase. Do not create empty packages for every future feature.

**Exit:** workspace editable installs and imports work; each active package has independent metadata; package dependencies respect the published boundaries; the example demonstrates the intended public style.

### 2. Specify core + DI before implementing it

Write the core + DI design note: metadata records, module graph, visibility/export lookup, provider forms, annotation inspection, scope caches, async factories, cycle detection, error messages, overrides, and resource ownership. Resolve the `Application.create()` API question here: recommend a synchronous factory that returns an unstarted application, followed by `await app.start()`, or an explicitly async `await Application.create(...)`; never mix both semantics. Prefer one canonical form.

Define state transitions (`new → starting → running → stopping → closed`) and rules for failed startup, repeated start/close, and shutdown timeout. Specify whether providers are eagerly checked or lazily instantiated, and which must be created at startup.

**Exit:** design covers success, invalid graphs, cycles, startup failure, and cleanup; public names and signatures have typed examples.

### 3. Build declarative core metadata and module graph

Implement `Module` metadata, module discovery, duplicate/cycle detection, deterministic graph ordering, imports, exports, and explicit global-module behavior. Keep decorators as metadata registration only. Prefer immutable metadata records and a registry scoped to classes/application construction rather than process-global mutable registries.

**Exit:** a graph can be built and validated without constructing providers; visibility checks reject unexported cross-module dependencies with actionable errors.

### 4. Build DI as an independently usable subsystem

Implement, in order:

1. Provider definitions: class, value, factory, alias, and typed tokens.
2. Constructor annotation inspection and clear failures for unsupported or unresolved parameters.
3. Module-aware lookup and exports.
4. Singleton scope, then transient scope, then request scope with an explicit request context.
5. Async providers and deterministic instance caching.
6. Circular dependency detection and preflight dependency graph validation.
7. Captive dependency detection (request-scoped dependency retained by singleton).
8. Provider overrides and disposal hooks needed by tests and application shutdown.

Prefer `Annotated` markers internally for explicit token injection. Keep protocols structural; do not assume a `Protocol` itself is a concrete runtime provider. Never use `eval` to resolve annotations.

**Exit:** resolution respects module visibility and scope semantics; errors show the dependency path; resources close once, in reverse creation/dependency order, including partial failure.

### 5. Implement application bootstrap and lifecycle

Build `Application` around a validated root module and container. Add bootstrap, readiness, graceful shutdown, configurable timeout, startup rollback, and idempotent close behavior. Implement lifecycle hooks with a documented order; initialize dependencies before dependents and shut down in reverse order.

**Exit:** an app can start, resolve a provider, and close cleanly without HTTP; failure injection confirms already-created resources are cleaned up.

### 6. Prove the core with examples and test support

Create a small modular example (for example, users importing an exported repository interface from a persistence module). Add unit coverage for graph/DI rules and application-level coverage for startup and shutdown. Establish `TestApplication` and overrides only after container semantics are stable.

**Exit:** example is understandable by reading module declarations; tests can replace providers without mutating global state.

### 7. Add HTTP as an optional ASGI capability

The ASGI boundary, route metadata, controller registration, request/response types, typed parameter binding, middleware, guards, interceptors, exception filters, and OpenAPI 3.1/Swagger/ReDoc documentation are implemented in `aether-http`. Continue this phase by hardening the execution contract, documenting the optional Pydantic validation adapter, and adding full ASGI server examples.

Use `Annotated` for explicit `Param`, `Query`, `Body`, and `Header` markers; reject ambiguous parameter binding with a useful startup error. Use a Pydantic adapter or optional extra rather than making validation a core dependency.

**Exit:** hello-world and modular API examples run on an ASGI server; request pipeline ordering and error behavior are documented and covered by focused tests.

### 8. Add configuration, events, and integration contracts

Add typed settings and environment overrides first, with file formats behind optional adapters. Add in-process async events with documented delivery and error semantics. Define public integration interfaces before database, Redis, or observability adapters. Keep adapters in optional extras and avoid promising distributed delivery from the in-process event bus.

**Exit:** applications without these extras still import and run; configuration validation occurs before readiness; event handlers have deterministic registration and shutdown behavior.

### 9. Add CLI and generators after APIs stabilize

Implement `new`, `dev`, `generate`, and `inspect` incrementally. Generate conventional Python packages and underscore filenames. `inspect` should use the same compiled metadata as startup and explain module visibility, provider construction, and routes. Add hot reload only after basic dev-server behavior is reliable.

**Exit:** generated output imports, follows the guide, and can be inspected without hidden conventions.

### 10. Production readiness and release

Complete API documentation, migration/version policy, supported dependency matrix, security and resource ownership review, compatibility checks, and benchmarks of realistic workloads. Optimize only after measuring; avoid a custom server or native extensions until results justify them. Publish core and optional packages according to proven boundaries.

**Exit:** clean install, documented quickstart, stable lifecycle/error contracts, tested supported combinations, and a release checklist with known limitations.

## Modern Python API examples

Examples below illustrate formatting and type style; exact names are subject to the core + DI design decision.

```python
from typing import Protocol

from aether import Injectable, Module


class UserRepository(Protocol):
    async def get(self, user_id: int) -> "User | None": ...


@Injectable()
class UserService:
    def __init__(self, repository: UserRepository) -> None:
        self._repository = repository

    async def get_user(self, user_id: int) -> "User | None":
        return await self._repository.get(user_id)


@Module(
    providers=[UserService, SqlUserRepository],
    exports=[UserService],
)
class UsersModule:
    """Own user operations and expose the user service."""
```

Prefer `from __future__ import annotations` where it improves forward references, while ensuring the framework resolves annotations safely. Use concrete tokens when multiple implementations satisfy the same protocol. Keep controller methods thin and use normal `async def`/`await` formatting; do not publish compressed, run-together code snippets.

## Review checklist for every change

- Does this belong in core, DI, HTTP, or an optional integration?
- Does it preserve module boundaries and dependency direction?
- Are public types, errors, and lifecycle behavior explicit?
- Is reflection limited to metadata compilation/startup?
- Are async resources owned and disposed deterministically?
- Are names, files, and examples idiomatic Python?
- Are focused tests and documentation updated with the behavior?
