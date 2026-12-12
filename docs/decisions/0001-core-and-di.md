<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# ADR 0001: Core and DI foundation

- Status: accepted for the initial implementation
- Date: 2026-12-13

## Context

Aether needs clear module boundaries, typed construction, and predictable resource ownership before adding HTTP. The public factory and DI semantics must be consistent and work without third-party runtime dependencies.

## Decisions

- Use a Python 3.12+ uv workspace. Each distribution has a `src` layout and its own `pyproject.toml`.
- `aether-di` is a generic container package and does not import core. `aether-core` depends on DI. HTTP and integrations remain separate packages and are not part of this milestone.
- `Application.create(root_module, ...)` is a synchronous factory that returns an unstarted application. Startup, resolution, and close are explicitly asynchronous: `await app.start()`, `await app.resolve(...)`, `await app.close()`.
- `@Module` and `@Injectable` only attach immutable declaration metadata. They perform no construction or I/O.
- Modules explicitly import other modules and explicitly export providers. A provider is visible in its owner module and to direct importing modules only when exported. Global modules are omitted until they have a concrete use case.
- Providers may be classes, values, async or sync factories, and aliases. Constructor dependencies use annotations; `Annotated[T, Inject(token)]` overrides a token when necessary.
- Provider scope defaults to singleton. Transient scope constructs per resolution. Request scope requires an active explicit request context and cannot be captured by a singleton.
- `use_value` providers and test values are externally owned; Aether does not call their cleanup methods. Use a class or factory provider for resources whose lifecycle Aether should own.
- Application startup validates module/provider graphs before creating instances, then eagerly creates singleton providers. Shutdown runs lifecycle hooks in reverse module order and closes created resources in reverse construction order.
- Startup failure closes resources already created and returns the original failure.
- The framework uses only the standard library in the core and DI packages at this stage.

## Consequences

- Applications can use the core without HTTP dependencies.
- Provider construction and annotation inspection happen during startup/resolution planning, not in an HTTP request loop.
- `Application.resolve()` is available only after successful startup.
- Tokens are hashable Python objects. Structural protocols are supported as annotations, but concrete implementations must be registered explicitly.
- Advanced features such as lazy providers, optional injection, global modules, context propagation across threads, and distributed events are deferred.
