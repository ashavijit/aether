<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

Let's establish this as a proper framework specification rather than just a collection of Python decorators.

The direction is a **NestJS-inspired, OOP-first Python backend framework**, but with a smaller core, stronger modularity, native Python typing, and a developer experience designed around consistency.

The central idea:

> An application is a composition of modules. Modules contain controllers, services, providers and other modules. The framework manages their dependencies, lifecycle, execution and communication.

# **Aether — Python Backend Framework**

# **AETHER**

Architecture v0.1

A modular, object-oriented Python backend framework.

**Compose modules. Inject dependencies. Build applications.**

# **OOP**

Class-first architecture

# **Async**

Async-first execution

# **Typed**

Python type-driven APIs

# **Modular**

Explicit dependency boundaries

## **1. Design philosophy**

The framework should have five fundamental rules:

1. Everything meaningful is a class: applications, modules, controllers, services, guards and middleware.
2. Dependencies are declared, resolved and managed by the framework.
3. Modules own their internal implementation and expose only explicitly exported providers.
4. Framework features are independently installable.
5. Developers should be able to understand an application by reading its module structure.

### **What we are borrowing and improving**

| Framework    | Concept                                        |
| ------------ | ---------------------------------------------- |
| NestJS       | Modules, DI, controllers, lifecycle            |
| Spring Boot  | Dependency injection and application lifecycle |
| FastAPI      | Type hints, validation, async support          |
| ASP.NET Core | Middleware and request pipeline                |
| Angular      | Hierarchical module/provider concepts          |

We should not replicate any of them completely. Aether should have its own consistent API.

# **2. Application syntax**

The application entry point should be intentionally small.

```
from aether import Applicationfrom app.main import AppModuleapp = Application.create(    AppModule,    title="Commerce API",    version="1.0.0",)app.listen(port=8000)
```

An application should not need to know about database connections, routes or services directly. Those belong to modules.

### **Application factory**

```
from aether import Applicationapp = await Application.create(    AppModule,    environment="development",)await app.start()
```

Proposed lifecycle methods:

```
await app.start()await app.listen(port=8000)await app.close()
```

The synchronous `listen()` API can be a convenience wrapper around the async runtime.

## **3. Module system**

This is the most important part of Aether.

A module is an independent unit of application functionality.

**Example application structure**

**AppModule**

**AuthModule**

**UsersModule**

**OrdersModule**

**PaymentsModule**

**DatabaseModule**

AppModule composes the application. Each feature module manages its own internal components.

### **Module definition**

```
from aether import Module@Module(    imports=[        DatabaseModule,    ],    controllers=[        UserController,    ],    providers=[        UserService,        UserRepository,    ],    exports=[        UserService,    ],)class UsersModule:    pass
```

The module decorator declares metadata. It should not instantiate services or perform I/O.

### **Module properties**

| Property      | Purpose                                   |
| ------------- | ----------------------------------------- |
| `imports`     | Modules this module depends on            |
| `controllers` | HTTP controllers owned by this module     |
| `providers`   | Services and other injectable components  |
| `exports`     | Providers accessible to importing modules |
| `config`      | Module-specific configuration             |
| `global`      | Explicitly shared module                  |

### **Module visibility**

Aether should enforce module boundaries.

For example:

- `UsersModule` owns `UserService`.
- `OrdersModule` imports `UsersModule`.
- `OrdersModule` can inject `UserService` because it is exported.
- Internal providers that are not exported remain private.

This avoids turning the entire application into one giant dependency container.

### **Global modules**

```
@Module(    global=True,    providers=[        LoggerService,        ConfigService,    ],    exports=[        LoggerService,        ConfigService,    ],)class CoreModule:    pass
```

Global modules should be used sparingly. Explicit imports should remain the default.

# **4. Dependency injection system**

DI should be one of the strongest features of Aether.

The framework should support constructor injection, provider tokens, scopes, factory providers, value providers and hierarchical resolution.

## **4.1 Constructor injection**

The default syntax should be clean Python typing.

```
from aether import Injectable@Injectable()class UserService:    def __init__(        self,        repository: UserRepository,        logger: LoggerService,    ):        self.repository = repository        self.logger = logger
```

No need for repeated `@Inject()` annotations when the dependency type is unambiguous.

## **4.2 Injection scopes**

Three primary scopes:

| Scope     | Lifetime         | Use case                        |
| --------- | ---------------- | ------------------------------- |
| Singleton | Application      | Database pools, configuration   |
| Request   | HTTP request     | Request context, user context   |
| Transient | Every resolution | Lightweight independent objects |

Syntax:

```
@Injectable(scope="singleton")class DatabaseService:    pass@Injectable(scope="request")class RequestContext:    pass@Injectable(scope="transient")class EmailFormatter:    pass
```

**Important:** Request-scoped dependencies must never be accidentally retained by singleton services. The container must detect and reject captive dependencies or require an explicit provider abstraction.

## **4.3 Custom provider registration**

Developers should not be restricted to class providers.

```
from aether import Provider@Module(    providers=[        Provider(            provide=PaymentGateway,            use_class=StripeGateway,        ),    ],)class PaymentsModule:    pass
```

Support four provider types:

**Class provider**

```
Provider(    provide=PaymentGateway,    use_class=StripeGateway,)
```

**Factory provider**

```
Provider(    provide=Database,    use_factory=create_database,    inject=[ConfigService],)
```

**Value provider**

```
Provider(    provide=APP_VERSION,    use_value="1.0.0",)
```

**Existing provider alias**

```
Provider(    provide=ILogger,    use_existing=LoggerService,)
```

## **4.4 Tokens and interfaces**

Use Python protocols and explicit tokens for abstract dependencies.

```
from typing import Protocolclass PaymentGateway(Protocol):    async def charge(        self,        amount: float,    ) -> PaymentResult:        ...
```

```
STRIPE_GATEWAY = Token[PaymentGateway]("stripe_gateway")
```

```
Provider(    provide=STRIPE_GATEWAY,    use_class=StripeGateway,)
```

Then:

```
@Injectable()class CheckoutService:    def __init__(        self,        gateway: Inject[STRIPE_GATEWAY],    ):        self.gateway = gateway
```

`Inject[T]` should be a framework typing marker implemented using `Annotated` internally, not a second dependency resolution mechanism.

## **4.5 DI container architecture**

**Application Container**

Root provider registry

**Module Container**

Module visibility and exports

**Resolution Engine**

Constructor dependency graph

**Scope Manager**

Singleton, request, transient

**Lifecycle Manager**

Creation and disposal

The container should also support:

- Circular dependency detection.
- Dependency graph validation before startup.
- Optional dependencies.
- Lazy providers.
- Async factories.
- Provider overrides for testing.
- Deterministic disposal.
- Useful dependency-resolution error messages.

My recommendation: use a custom lightweight container rather than depending on an external DI library. DI is fundamental to the framework's identity.

# **5. HTTP architecture**

The HTTP layer should be a package, not the framework itself.

The core framework should be capable of running CLI applications, workers and scheduled tasks without installing HTTP dependencies.

## **5.1 Controllers**

```
from aether.http import Controller, Get, Post, Put, Delete@Controller("/users")class UserController:    def __init__(self, users: UserService):        self.users = users    @Get("/")    async def find_all(self):        return await self.users.find_all()    @Get("/{id}")    async def find_one(self, id: int):        return await self.users.find(id)    @Post("/")    async def create(self, body: CreateUser):        return await self.users.create(body)    @Put("/{id}")    async def update(self, id: int, body: UpdateUser):        return await self.users.update(id, body)    @Delete("/{id}")    async def delete(self, id: int):        return await self.users.delete(id)
```

The controller should handle HTTP concerns and delegate business logic to services.

## **5.2 Request parameter decorators**

Support explicit parameter decorators when needed.

```
from aether.http import (    Param,    Query,    Body,    Header,    CurrentUser,)@Get("/{id}")async def find_user(    self,    id: Annotated[int, Param()],    search: Annotated[str | None, Query()] = None,):    ...
```

For simpler cases, infer parameter sources from type annotations and HTTP context. However, ambiguous parameters should require explicit declarations.

## **5.3 DTO and validation**

```
from aether import DTOfrom aether.validation import Fieldclass CreateUser(DTO):    name: str = Field(        min_length=2,        max_length=100,    )    email: str = Field(        email=True,    )    age: int = Field(        ge=18,    )
```

```
@Post("/")async def create_user(self, body: CreateUser):    return await self.users.create(body)
```

DTO validation should happen before the controller method executes.

Pydantic should be supported through an adapter, not embedded throughout the core.

## **5.4 Middleware**

Middleware operates at the HTTP pipeline level.

```
from aether.http import Middleware, Request, Response@Middleware()class LoggingMiddleware:    async def handle(        self,        request: Request,        next,    ) -> Response:        print(request.method, request.url)        response = await next()        return response
```

Application registration:

```
app.use(LoggingMiddleware)
```

## **5.5 Guards**

Guards decide whether a request can enter a handler.

```
from aether.http import Guard@Guard()class AuthGuard:    async def can_activate(self, context) -> bool:        user = await context.authenticate()        return user is not None
```

Apply to controllers or individual routes:

```
@Controller("/admin")@UseGuards(AuthGuard)class AdminController:    ...
```

## **5.6 Interceptors**

Interceptors wrap execution.

```
@Interceptor()class ResponseInterceptor:    async def intercept(self, context, next):        result = await next()        return {            "success": True,            "data": result,        }
```

## **5.7 Exception filters**

```
@Catch(NotFoundError)class NotFoundFilter:    async def catch(self, error, context):        return JSONResponse(            status_code=404,            content={"message": str(error)},        )
```

## **5.8 Execution pipeline**

The order should be predictable:

**Incoming HTTP Request**

Middleware

Route Matching

Guards

Interceptors (before)

Parameter Resolution + Validation

Controller Handler

Interceptors (after)

Response Serialization

**HTTP Response**

Exception filters should handle exceptions raised at the appropriate pipeline boundaries. This order should be documented and tested as part of the public contract.

# **6. Events and inter-module communication**

Modules should not need to import one another's internal services for every communication pattern.

Introduce an event system.

```
from aether.events import Event, OnEventclass UserCreated(Event):    user_id: int    email: str
```

Publishing:

```
@Injectable()class UserService:    def __init__(self, events: EventBus):        self.events = events    async def create(self, data):        user = await self.repository.create(data)        await self.events.publish(            UserCreated(                user_id=user.id,                email=user.email,            )        )        return user
```

Subscribing:

```
@Injectable()class WelcomeEmailHandler:    @OnEvent(UserCreated)    async def handle(self, event: UserCreated):        await self.email.send(event.email)
```

The event system should initially support in-process asynchronous events.

Later, introduce Redis Streams, NATS and other transport adapters. Do not promise distributed delivery semantics for the in-memory event bus.

# **7. Lifecycle architecture**

The lifecycle is a defining feature of an application framework.

Every module and injectable provider should have predictable initialization and shutdown behavior.

## **7.1 Lifecycle interfaces**

```
from aether.lifecycle import (    OnModuleInit,    OnApplicationReady,    OnApplicationShutdown,)@Injectable()class DatabaseService(    OnModuleInit,    OnApplicationShutdown,):    async def on_module_init(self):        await self.connect()    async def on_application_shutdown(self):        await self.disconnect()
```

Proposed lifecycle hooks:

| Hook                       | When                                |
| -------------------------- | ----------------------------------- |
| `on_module_init`           | Module dependencies are resolved    |
| `on_application_bootstrap` | Application initialization finishes |
| `on_application_ready`     | Application is ready to serve       |
| `on_application_shutdown`  | Graceful shutdown starts            |
| `on_module_destroy`        | Module resources are disposed       |

## **7.2 Application lifecycle**

1. **Create application**

   Load root module and application settings.
2. **Discover modules**

   Build module graph and validate dependencies.
3. **Initialize providers**

   Instantiate singleton dependencies in dependency order.
4. **Initialize modules**

   Execute module initialization hooks.
5. **Bootstrap infrastructure**

   Register routes, middleware, events and adapters.
6. **Application ready**

   Mark application healthy and begin serving.
7. **Graceful shutdown**

   Stop accepting requests, drain work and dispose resources.

Important implementation detail: initialization should follow dependency order, while shutdown should generally reverse that order.

Shutdown must also be bounded by configurable timeouts.

# **8. Package architecture**

The framework should be a monorepo with separately publishable packages.

Proposed distribution:

| Package          | Responsibility                               |
| ---------------- | -------------------------------------------- |
| `aether`         | Main public API and application facade       |
| `aether-core`    | Application, modules, metadata, lifecycle    |
| `aether-di`      | Dependency injection container               |
| `aether-http`    | Routing, request pipeline, HTTP abstractions |
| `aether-config`  | Settings and environment loading             |
| `aether-events`  | Event bus and subscribers                    |
| `aether-cli`     | CLI and project scaffolding                  |
| `aether-testing` | Test application and provider overrides      |

Optional integrations:

| Package                | Responsibility               |
| ---------------------- | ---------------------------- |
| `aether-postgres`      | PostgreSQL adapter           |
| `aether-redis`         | Redis integration            |
| `aether-sqlalchemy`    | SQLAlchemy integration       |
| `aether-celery`        | Celery integration           |
| `aether-nats`          | NATS messaging               |
| `aether-observability` | Logging, metrics and tracing |

These should be optional dependencies, not required by `pip install aether`.

## **8.1 Internal source structure**

```
aether/
├── packages/
│   ├── core/
│   │   └── src/aether_core/
│   │       ├── application/
│   │       ├── modules/
│   │       ├── metadata/
│   │       ├── lifecycle/
│   │       ├── plugins/
│   │       └── exceptions/
│   │
│   ├── di/
│   │   └── src/aether_di/
│   │       ├── container.py
│   │       ├── resolver.py
│   │       ├── providers.py
│   │       ├── scopes.py
│   │       ├── tokens.py
│   │       └── graph.py
│   │
│   ├── http/
│   │   └── src/aether_http/
│   │       ├── controllers/
│   │       ├── routing/
│   │       ├── middleware/
│   │       ├── guards/
│   │       ├── interceptors/
│   │       ├── filters/
│   │       ├── requests/
│   │       └── responses/
│   │
│   ├── config/
│   ├── events/
│   ├── cli/
│   ├── testing/
│   └── integrations/
│
├── examples/
├── benchmarks/
├── docs/
├── tests/
├── pyproject.toml
└── README.md
```

### **Dependency direction**

The most important architectural constraint:

- `core` must not depend on `http`.
- `di` must not depend on `http`.
- `http` can depend on `core` and `di`.
- Integrations depend on the public extension interfaces.
- The public `aether` package aggregates the required packages.

This prevents framework coupling and keeps non-HTTP applications possible.

# **9. Plugin and extension system**

Aether should support two different concepts:

- **Modules:** Application-level business functionality.
- **Plugins:** Framework-level extensions that add capabilities.

For example, a `PaymentsModule` is an application module. A PostgreSQL adapter is a framework integration.

### **Plugin definition**

```
from aether.plugins import Plugin@Plugin(    name="postgres",    version="1.0",)class PostgresPlugin:    async def install(self, context):        context.register(PostgresProvider)    async def shutdown(self, context):        await context.dispose(PostgresProvider)
```

Register it:

```
app.install(PostgresPlugin)
```

The plugin system should provide:

- Extension registration.
- Configuration hooks.
- Dependency declarations.
- Startup and shutdown hooks.
- Compatibility/version checks.
- Optional capabilities.

Plugins must use public extension interfaces. They should not modify internal framework state directly.

# **10. Configuration system**

Configuration should be typed, validated and environment-aware.

### **Application settings**

```
from aether.config import Settingsclass DatabaseSettings(Settings):    host: str = "localhost"    port: int = 5432    database: str    username: str    password: strclass AppSettings(Settings):    environment: str = "development"    debug: bool = False    database: DatabaseSettings
```

Load settings:

```
config = AppSettings.load(    file="config.jsonc",    env_prefix="APP",)
```

Support:

1. Default values.
2. JSON/JSONC configuration.
3. Environment variable overrides.
4. Secrets through external secret providers.
5. Validation at application startup.
6. Separate environment configurations.

Avoid building a complicated configuration language. Python types should remain the primary source of truth.

# **11. CLI and developer experience**

The CLI should be one of Aether's strongest selling points.

Proposed commands:

```
# Create a project
aether new commerce-api

# Start development server
aether dev

# Production server
aether start

# Generate components
aether generate module users
aether generate controller users
aether generate service users
aether generate middleware logger

# Inspect architecture
aether inspect modules
aether inspect providers
aether inspect routes

# Testing
aether test

# Build/deployment checks
aether check
```

### **Generated project structure**

```
commerce-api/
├── app/
│   ├── main.py
│   ├── app.module.py
│   │
│   ├── users/
│   │   ├── users.module.py
│   │   ├── users.controller.py
│   │   ├── users.service.py
│   │   ├── users.repository.py
│   │   └── dto/
│   │
│   ├── auth/
│   │   ├── auth.module.py
│   │   ├── auth.controller.py
│   │   └── auth.service.py
│   │
│   └── shared/
│
├── config/
│   └── app.jsonc
│
├── tests/
├── pyproject.toml
└── README.md
```

One Python-specific adjustment: Python module filenames should normally use underscores rather than dots. The actual generated structure should therefore use `app_module.py`, `users_module.py`, etc. Dots are useful for the conceptual naming convention, not the filesystem.

### **Developer tooling**

I would prioritize:

- Hot reload.
- Route inspection.
- Dependency graph inspection.
- Startup validation.
- Structured exception reporting.
- Automatic OpenAPI generation.
- Built-in test application.
- Typed CLI generators.

A developer should be able to run `aether inspect providers` and understand exactly how a service is constructed.

# **12. Testing architecture**

Testing must be designed into the DI container from day one.

### **Unit testing**

```
async def test_create_user():    service = UserService(        repository=FakeUserRepository(),        logger=FakeLogger(),    )    user = await service.create(        CreateUser(            name="Avijit",            email="test@example.com",        )    )    assert user.email == "test@example.com"
```

### **Application testing**

```
from aether.testing import TestApplicationasync def test_users_endpoint():    async with TestApplication(AppModule) as app:        app.override(            UserRepository,            FakeUserRepository,        )        response = await app.client.get("/users")        assert response.status_code == 200
```

### **Testing capabilities**

- Provider overrides.
- Mock providers.
- Module isolation.
- HTTP test client.
- Lifecycle testing.
- Event testing.
- Async test fixtures.
- Database test transactions.

# **13. Advanced capabilities — future direction**

These should not enter the initial release, but the architecture should leave room for them.

| Capability      | Proposed API             |
| --------------- | ------------------------ |
| Background jobs | `@Job()`                 |
| Scheduled tasks | `@Schedule()`            |
| WebSockets      | `@WebSocketController()` |
| Authentication  | `@UseGuards()`           |
| Authorization   | `@Roles()`               |
| Rate limiting   | `@Throttle()`            |
| Caching         | `@Cache()`               |
| Transactions    | `@Transactional()`       |
| Health checks   | `@HealthCheck()`         |
| OpenTelemetry   | Observability plugin     |
| Microservices   | Transport adapters       |

Example future job API:

```
@Job(queue="emails")class SendWelcomeEmail:    async def execute(self, payload: EmailPayload):        ...
```

Example scheduled task:

```
@Injectable()class CleanupService:    @Schedule.cron("0 0 * * *")    async def cleanup(self):        ...
```

These APIs should only be finalized once their execution semantics are designed. For example, job retries, idempotency and scheduling persistence cannot be left implicit.

# **14. Runtime and performance architecture**

The framework should use a small number of well-defined runtime abstractions.

| Layer              | Initial implementation                                  |
| ------------------ | ------------------------------------------------------- |
| HTTP server        | ASGI                                                    |
| HTTP adapter       | Starlette-compatible adapter or own lightweight adapter |
| Routing            | Framework-owned route registry                          |
| DI                 | Custom container                                        |
| Validation         | Pydantic adapter                                        |
| Async runtime      | asyncio                                                 |
| HTTP serialization | JSON                                                    |
| Database           | Integration adapters                                    |

I would use ASGI as the transport contract rather than writing a custom HTTP server.

The framework should own its controller abstraction and execution pipeline, while allowing different ASGI server implementations.

### **Performance priorities**

- Resolve singleton dependencies once.
- Compile dependency graphs during bootstrap.
- Avoid reflection during every HTTP request.
- Cache route matching structures.
- Keep request-scoped allocation lightweight.
- Avoid unnecessary middleware layers.
- Support async and synchronous handlers without blocking the event loop.

Do not optimize the framework by prematurely introducing Rust or C extensions. First establish a clean Python runtime and benchmark it against FastAPI and Starlette.

# **15. Implementation roadmap**

I recommend building this in eight phases. The DI container and module graph are the foundation; HTTP should come later.

## **Development roadmap**

Proposed milestones, not fixed delivery dates.

1. **Phase 1 — Core architecture**

   Foundation
   - Application class and factory.
   - Decorator metadata registry.
   - Module definition and discovery.
   - Module dependency graph.
   - Bootstrap and shutdown orchestration.
2. **Phase 2 — Dependency injection**
   - Provider registry.
   - Constructor injection.
   - Token-based injection.
   - Singleton, request and transient scopes.
   - Factory and value providers.
   - Circular dependency detection.
3. **Phase 3 — HTTP framework**
   - ASGI application integration.
   - Controller registration.
   - Route decorators.
   - Request and response abstractions.
   - DTO validation.
   - Middleware, guards and interceptors.
4. **Phase 4 — Configuration and events**
   - Typed configuration.
   - JSONC support.
   - Event bus.
   - Lifecycle hooks.
   - Exception handling.
5. **Phase 5 — Developer tooling**
   - CLI.
   - Project generator.
   - Module/controller/service generators.
   - Hot reload.
   - Dependency graph inspection.
   - Route inspection.
6. **Phase 6 — Testing**
   - TestApplication.
   - Provider overrides.
   - HTTP testing.
   - Module isolation.
   - Lifecycle and event tests.
7. **Phase 7 — Integrations**
   - PostgreSQL.
   - Redis.
   - SQLAlchemy.
   - Authentication.
   - OpenAPI.
   - Logging and observability.
8. **Phase 8 — Production readiness**
   - Performance benchmarks.
   - Security review.
   - Memory and resource management.
   - Compatibility testing.
   - Documentation.
   - First stable release.

## **16. Initial release scope**

I would be strict about what goes into v1.0.

**Aether v1.0**

Target scope

**Must have**

- Application bootstrap
- Module system
- Custom DI container
- Three dependency scopes
- Provider tokens and factories
- Lifecycle hooks
- HTTP controllers and routing
- Middleware and guards
- DTO validation
- Typed configuration
- Exception handling
- Testing utilities
- CLI generators
- OpenAPI integration

**Defer until after v1.0**

- Distributed microservices runtime
- Built-in message broker
- Job scheduling infrastructure
- Distributed transactions
- Custom serialization protocol
- Rust-based performance extensions

## **17. Final design decisions to lock**

These are the architectural decisions I would adopt before implementation.

| Decision                 | Recommendation                      |
| ------------------------ | ----------------------------------- |
| Programming model        | OOP and class-first                 |
| Python version           | Python 3.12+ initially              |
| Application architecture | Modular monolith                    |
| Module registration      | Declarative decorators              |
| Dependency injection     | Custom container                    |
| Dependency discovery     | Python type annotations             |
| HTTP architecture        | ASGI                                |
| Async execution          | asyncio                             |
| Configuration            | Typed Python + JSONC                |
| Validation               | Pydantic adapter                    |
| Package management       | Independent distributions           |
| Runtime reflection       | Bootstrap-time metadata compilation |
| Extension model          | Plugin and adapter architecture     |

## **18. The most important architectural challenge**

I would spend the most engineering effort on three components:

**01. Dependency injection**

Highest priority

It determines application construction, scope handling, testing, module boundaries and resource ownership.

**02. Module graph**

It determines how applications scale without becoming tightly coupled. Module visibility and exports must be enforced.

**03. Lifecycle orchestration**

It determines whether resources are initialized, shared, cleaned up and shut down correctly.

## **19. Suggested first repository structure**

I would start with this repository rather than creating every integration package immediately.

```
aether/
├── packages/
│   ├── aether-core/
│   ├── aether-di/
│   ├── aether-http/
│   ├── aether-config/
│   ├── aether-events/
│   ├── aether-cli/
│   └── aether-testing/
│
├── examples/
│   ├── hello-world/
│   ├── modular-api/
│   └── dependency-injection/
│
├── docs/
│   ├── architecture/
│   ├── getting-started/
│   ├── fundamentals/
│   └── api-reference/
│
├── benchmarks/
├── tests/
├── scripts/
├── pyproject.toml
└── README.md
```

One implementation rule: keep the public API stable and keep internal packages independently testable. The `aether` facade should re-export commonly used symbols so developers don't need to import everything from internal packages.

# **20. My recommendation: build the DI engine first**

Before implementing controllers, CLI generators or database integrations, prove that this works:

```
@Module(    providers=[        UserService,        UserRepository,        DatabaseService,    ],    exports=[        UserService,    ],)class UsersModule:    pass
```

```
@Injectable()class UserService:    def __init__(        self,        repository: UserRepository,        database: DatabaseService,    ):        self.repository = repository        self.database = database
```

```
app = Application.create(AppModule)await app.start()users = await app.resolve(UserService)await app.close()
```

If this can work reliably, including module visibility, dependency scopes, async initialization and cleanup, we have the foundation for the rest of the framework.

**The key is to build a framework, not another HTTP wrapper.** Its identity should be the application composition model, DI engine and lifecycle system. HTTP is just its first major capability.

My suggested immediate next engineering artifact is a detailed **Core + DI technical design document**, defining the actual Python classes, interfaces, metadata storage, dependency graph algorithm, resolution algorithm, scope cache and lifecycle state machine before writing the implementation.