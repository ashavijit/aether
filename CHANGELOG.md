<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Changelog

Package versions are managed independently. Entries name the distributions they apply to.

## 0.4.0 — unreleased

### Added

- FastAPI-parity HTTP & integration features: `Field` constraints (`gt`, `ge`, `lt`, `le`, `min_length`, `max_length`, `pattern`), `Literal[...]` support, structured `422` `errors` payloads, and `response_model` output filtering in `aether_http`.
- Per-route `Depends()` with sync/async `yield` cleanup (`AsyncExitStack`), nested sub-dependencies, and zero-setup `BackgroundTasks` in `aether_http`.
- OAuth2 OpenAPI 3.1 flows (`OAuth2PasswordBearer`, `OAuth2AuthorizationCodeBearer`, `@ApiOAuth2`), `Range` (`206 Partial Content` / `416`) in `FileResponse` & `StaticFilesMiddleware`, and `negotiate_media_type` / `negotiate_response` content negotiation.
- Real `PostgresDatabase` (`asyncpg` pool + `transaction()`) in `aether_database`, `SqliteDatabase.transaction()`, and `RedisCacheStore` + `RedisAsyncioQueueClient` (`redis.asyncio`) in `aether_redis`.

- Pluggable queue backends (`QueueBackend`, `InMemoryQueueBackend`, `SqliteQueueBackend`, `RedisQueueBackend`, `RedisQueueClient`), customizable Lua scripts (`RedisQueueScripts`, `run_script`), `concurrency` worker scaling, and `dead_letters_async()` in `aether_jobs`.
- Stdlib HS256 JWT authentication (`JwtConfig`, `JwtService`, `JwtError`, `JwtAuthGuard`, `@Public()`, `is_public`), `hash_password` / `verify_password` (`scrypt`), and seamless `PermissionsGuard` composition in `aether_http`.
- Prebuilt `aether-native` Rust wheel build matrix workflow (`.github/workflows/native-wheels.yml`) and optional PyPI Trusted Publishing (`use_oidc`) in `.github/workflows/publish-pypi.yml`.
- `Optional()` dependency marker and `forward_ref(...)` / `ForwardRef` for circular modules and deferred DI tokens (`aether_di`, `aether_core`, `aether`).
- Global enhancers on `ASGIAdapter` (`use_global_guards`, `use_global_pipes`, `use_global_interceptors`, `use_global_filters`) and DI tokens (`APP_GUARD`, `APP_PIPE`, `APP_INTERCEPTOR`, `APP_FILTER`).
- `MiddlewareConsumer`, `MiddlewareConfigProxy`, `MiddlewareRouteSpec`, and `module.configure(consumer)` for route-scoped and excluded middleware.
- `create_param_decorator` / `CustomParamMarker` backed by `ExecutionContext`.
- Multipart file upload parsing (`Request.multipart()`, `UploadedFile`, `FileField`) and `FileInterceptor` (size/type/required validation).
- `ClassSerializerInterceptor` with `@Exclude`, `@Expose`, and `@Transform` field metadata.
- `SecurityHeadersMiddleware`, `CSRFMiddleware`, and `ASGIAdapter.enable_problem_details()` (RFC 9457 `application/problem+json`).
- OpenAPI decorators: `@ApiTags`, `@ApiQuery`, `@ApiHeader`, `@ApiExcludeEndpoint`, and `ApiProperty`.
- Async job queues in `aether_jobs`: `QueueModule.for_root()`, `QueueService`, `@Processor`, `@Process`, `Job`, `JobStatus` with retries and dead-lettering.
- Pluggable microservice transports in `aether_events`: `Transport`, `ClientProxy`, `InMemoryClientProxy`, `TcpServer`, `TcpClientProxy`, `@EventPattern`, and `ClientsModule.register()`.
- WebSocket room management (`WebSocketRoomManager`, `session.join`, `session.leave`, `session.broadcast`) and `@UseGuards`/`@UsePipes` execution on `@SubscribeMessage` handlers.
- Interactive DI container REPL (`aether repl` / `aether repl --debug`) in `aether_cli`.
- `@Memoize(ttl_seconds)` and `@Timeout(seconds)` async method resilience decorators in `aether_core` / `aether`.
- `@Deprecated(sunset=...)`, `@Idempotent(ttl_seconds=...)` / `IdempotencyInterceptor`, and `@RequirePermissions(...)` / `PermissionsGuard` in `aether_http`.
- Expanded CI checks (Python 3.12/3.13 matrix, CLI smoke checks, `modular_api` example tests, banned-filename & copyright header PR gates, `uv lock --check`) and added `benchmarks/framework_comparison.py`.
- Optimized `ValidationPipe` (cached dataclass field/type plans) and `ASGIAdapter` hot paths (skipping `request_context()` when no `Scope.REQUEST` providers exist and reusing singleton pipes/middleware lists), cutting JSON POST memory footprint by ~5x (`75.2 KB` peak) and boosting throughput to `11,321 req/s`.
- Added `O(1)` static hash-map + segment-trie Radix routing in `Router`, `ASGIAdapter.handle_direct(...)`, built-in HTTP/1.1 keep-alive `AetherHttpServer` (`aether start --engine native`), and optional `orjson` acceleration.
- Added optional `aether-native` Rust crate (`packages/native/`, `PyO3` + `tokio` + `hyper` + `matchit`) exposing `NativeHttpServer`, `NativeRouter`, `RustHttpServer`, `aether start --engine rust`, and zero-`asyncio` sync dispatch (`start_sync` / `ASGIAdapter.handle_sync` / `Container.resolve_in_module_sync`).

## 0.3.0 — unreleased

### Added

- `CircuitBreaker`, `CircuitBreakerConfig`, `CircuitOpenError`, and `CircuitState` in `aether_core` / `aether`.
- `retry_async` and `@Retry` exponential-backoff retry helper and decorator in `aether_core` / `aether`.
- `PageRequest`, `Page[T]`, and `paginate` offset pagination primitives in `aether_core` / `aether`.
- `Application.is_ready` readiness probe property in `aether_core`.
- URI-based API versioning via `@Version(...)` decorator and `ASGIAdapter.enable_versioning(prefix="v")`.
- `FileResponse(path, *, filename=None, media_type=None)` in `aether_http`.
- URL-encoded form body parsing via `Request.form()` and `Form` parameter marker.
- `MemoryHealthIndicator` and `DiskHealthIndicator` in `aether_http.health`.
- `TrimPipe` and `LowercasePipe` transformation pipes in `aether_http.pipes`.
- `ETagMiddleware` (SHA-256 `ETag` + `304 Not Modified` on `If-None-Match`) and `CORSMiddleware` `expose_headers` / `max_age` options.

## 0.2.0 — unreleased

### Added

- `RateLimitGuard` and `RateLimitConfig` with `TooManyRequestsException` (HTTP 429).
- `CompressionMiddleware` (gzip response compression with `Vary: Accept-Encoding`).
- `LoggingMiddleware` (structured request/status/duration access logging).
- `RequestIdMiddleware` (correlates `x-request-id` and populates `request.state['request_id']`).
- `TimeoutInterceptor` with `RequestTimeoutException` (HTTP 408).
- `CacheInterceptor` and `@CacheTTL` for in-memory GET response caching.
- `Cookies` parameter marker and `list[...]` multi-value query parameter binding.
- `@ResponseHeader` decorator, `StreamingResponse`, and `SSEResponse` / `ServerSentEvent`.
- `@Cron` 5-field cron decorator and `next_cron_delay` in `aether-jobs`.
- `StaticFilesMiddleware` (path-traversal-safe static asset serving) and `aether info`, `aether doctor`, `aether test`, and `aether build` CLI commands.
- Updated `examples/modular_api` with `RequestIdMiddleware`, `LoggingMiddleware`, `CORSMiddleware`, `CompressionMiddleware`, `HealthController` (`/health`), `StreamingResponse` (`/users/export`), `SSEResponse` (`/users/stream`), and `@ResponseHeader`.
- Branch coverage enforcement (`>= 90%`) in CI.

## 0.1.0 — 2026-12-13

### Added

- `aether-di`: module-scoped providers, dependency validation, async scopes, and cleanup.
- `aether-core`: module composition and application lifecycle.
- `aether`: public facade.
- `aether-testing`: async test application and provider overrides.
- `aether-http`: ASGI controllers, request binding, middleware, guards, interceptors,
  exception filters, and OpenAPI/Swagger/ReDoc support.
- `aether-config`: typed JSON settings and prefixed environment overrides.
- `aether-cli`: project config checking, app inspection, generators, server commands,
  and versioned dependency-lock handling.
- `aether-events`: in-process `EventBus` (`@OnEvent`), `MessageBus` (`@MessagePattern`), and `EventsModule.for_root()`.
- `aether-jobs`: `SchedulerService` (`@Interval`) and `ScheduleModule.for_root()`.
- `aether-database`: `DatabaseAdapter` protocol, async `SqliteDatabase`, and `DatabaseModule.for_root()` / `for_root_async()`.
- `aether-redis`: `CacheStore` protocol, `InMemoryCacheStore`, and `RedisModule.for_root()` / `for_root_async()`.
- `DynamicModule`, `@SetMetadata`, `Reflector`, `ExecutionContext`, `ValidationPipe` (with Pydantic `model_validate` support), `@UsePipes`, `CORSMiddleware`, `RedirectResponse`, `max_body_bytes` protection, `ASGIAdapter.set_global_prefix()`, `HealthCheckService`, built-in HTTP exceptions (`BadRequestException`, `UnauthorizedException`, `ForbiddenException`, `NotFoundException`, `ConflictException`, `InternalServerErrorException`), and `@WebSocketGateway` / `@SubscribeMessage`.
- `LICENSE`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, GitHub issue/PR templates, `benchmarks/di_and_http_bench.py`, and PR CI workflow.
- Modular hello-world and feature-oriented CRUD API examples.

### Changed

- chore(release): bump version to 0.1.3 (`dd0a005`)
- feat: FastAPI parity (Field, Depends, BackgroundTasks, OAuth2, Range 206, Postgres/Redis drivers) (#9) (`e06446e`)
- ci: dispatch aether-released event to aether-docs after PyPI publish (`f4ab9dc`)
- chore(release): bump version to 0.1.2 (`4aede42`)
- feat(jobs): add customizable atomic Lua scripts to RedisQueueBackend (`740e34d`)
- feat(http): add stdlib HS256 JWT auth, scrypt password hashing, JwtAuthGuard & @Public() (#7) (`a24dbae`)
- CI: Add aether-native prebuilt wheels matrix & PyPI OIDC Trusted Publishing (#6) (`22508e1`)
- docs: update README for single aether-framework PyPI package (`6f6d3a8`)
- build: publish consolidated aether-framework 0.1.1 package (`31b3634`)
- build: add lockstep version bump/check script (`37d9b03`)
- ci: use gh-action-pypi-publish with skip-existing (`6dd5927`)
- ci: keep PyPI publish workflow manual only (`a4a30c7`)
- build: use aether-framework prefix for PyPI distributions (`b333efe`)
- build: rename PyPI distributions to aether-py* (`65eeb1b`)
- ci: add PyPI publish workflow (`7cd3a19`)
- docs(agents): add Pyright/Pylance, Rust split, and config/lock rules (`db79f88`)
- chore: remove planning markdown files and add tag-triggered release script/workflow (`4327c4d`)
- feat: v0.4.0 — NestJS parity (global enhancers, MiddlewareConsumer, uploads, serializer, security, queues, transports, WS rooms, REPL) (#4) (`0785bb0`)
- Merge pull request #3 from ashavijit/feat/v0.3-features (`b7981b5`)
- Merge pull request #2 from ashavijit/feat/v0.2-features (`b3fe17d`)
- Add post-merge workflow to auto-update CONTRIBUTORS.md and CHANGELOG.md (`37f80b9`)
- Removed all `typing.Any` usages across packages and enforced zero `Any` in architecture tests.
- Modularized `aether-cli`, `aether-config`, and `aether-testing` into focused submodules.
- Added `@Global()`, `@HttpCode()`, and lifecycle protocols (`OnModuleInit`, `OnModuleDestroy`, `OnApplicationBootstrap`, `OnApplicationShutdown`).
- Added `TestHttpClient` and `TestResponse` in `aether-testing` plus `tests/e2e/` HTTP and CLI E2E test suites.
- Added `aether prod`, `aether install --from-lock`, `aether g resource|guard|interceptor|filter`, and `python -m aether_cli`.
- Updated `examples/modular_api` with `PATCH /users/{user_id}`, `PatchUserDto`, `@ApiResponse(404)`, and `on_module_destroy`.
- Added `docs/reference/public-api.md`, `scripts/check.py`, `.gitignore`, and `.github/workflows/ci.yml`.
- Added the modular in-memory CRUD HTTP example and its ASGI behavior coverage.
- Clarified `HEAD` and no-content response behavior in the HTTP guide.
- Added package source paths for Pyright/Pylance and mypy across all distributions.
