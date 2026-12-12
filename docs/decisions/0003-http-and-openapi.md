<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# ADR 0003: HTTP routing and API documentation

- Status: accepted
- Date: 2026-12-13

## Decisions

- HTTP remains an optional `aether-http` distribution. It implements ASGI directly and does not require an ASGI framework or server at runtime.
- Python's `asyncio` is part of the standard library; applications do not install it. Uvicorn is an optional `aether-http[server]` extra for running an ASGI app over a network.
- Controller, route, parameter, guard, interceptor, filter, and response metadata are compiled at application startup. Per-request code uses the compiled route and binding plans.
- Controllers are module-owned injectable providers. A controller can resolve local providers and explicitly exported providers from imported modules.
- Parameters use `Annotated` markers for `Param`, `Query`, `Header`, and `Body`. Unmarked parameters matching a path name bind from the path; other unmarked values bind from the query string. JSON request DTOs use dataclasses; Pydantic remains an optional future adapter.
- The HTTP execution order is middleware, route matching, guards, interceptors, binding/conversion, handler, response conversion, and exception filters for errors in route execution.
- OpenAPI 3.1 is generated from the compiled route metadata and Python type annotations. Swagger UI is served at `/docs`, ReDoc at `/redoc`, and the JSON schema at `/openapi.json` by default. Each URL can be disabled or customized.
- The documentation pages load pinned Swagger UI/ReDoc browser assets from public CDNs. The OpenAPI JSON endpoint remains usable without those assets.

## Consequences

- Core and DI do not import HTTP. ASGI server dependencies are optional.
- Request-scoped DI is opened for each HTTP request and cleaned up after the response is prepared.
- HTTP validation currently supports scalar conversions and dataclass bodies; it does not claim Pydantic compatibility.
- Interactive documentation requires browser access to the configured CDN. Deployments that prohibit external assets may disable the UI endpoints and serve bundled assets separately.
