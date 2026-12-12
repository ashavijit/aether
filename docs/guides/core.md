<!-- Copyright (c) 2026 Aether contributors. -->
<!-- Version: 0.1.0 -->

# Core and dependency injection

This guide describes the first working Aether runtime. The `aether` facade re-exports common symbols; package internals import directly from `aether_core` or `aether_di`.

## Compose modules

```python
from aether import Application, Injectable, Module


@Injectable()
class UserService:
    async def get(self, user_id: int) -> dict[str, int]:
        return {"id": user_id}


@Module(
    providers=[UserService],
    exports=[UserService],
)
class UsersModule:
    """Own user operations and expose the user service."""


@Module(imports=[UsersModule])
class AppModule:
    """Compose the application modules."""
```

Decorators attach immutable metadata. Providers are constructed by the application at startup, not when Python imports the module.

## Start, resolve, and close

```python
app = Application.create(AppModule, title="Users API")
await app.start()
try:
    users = await app.resolve(UserService)
    user = await users.get(42)
finally:
    await app.close()
```

`Application.create()` is synchronous and returns an unstarted application. `start`, `resolve`, and `close` are asynchronous. Startup validates module visibility and dependency graphs before constructing singleton providers. If startup fails, resources already created are closed and the application cannot be restarted.

## Declare explicit provider tokens

```python
from typing import Annotated, Protocol

from aether import Inject, Injectable, Module, Provider, Token


class PaymentGateway(Protocol):
    async def charge(self, amount: int) -> str: ...


PAYMENT_GATEWAY = Token[PaymentGateway]("payment_gateway")


class StripeGateway:
    async def charge(self, amount: int) -> str:
        return f"stripe-charge-{amount}"


@Injectable()
class CheckoutService:
    def __init__(
        self,
        gateway: Annotated[PaymentGateway, Inject(PAYMENT_GATEWAY)],
    ) -> None:
        self._gateway = gateway

    async def checkout(self, amount: int) -> str:
        return await self._gateway.charge(amount)


@Module(
    providers=[
        Provider(provide=PAYMENT_GATEWAY, use_class=StripeGateway),
        CheckoutService,
    ],
    exports=[CheckoutService],
)
class PaymentsModule:
    """Keep the gateway implementation private to the payments module."""
```

Unambiguous class annotations can be injected directly. Use `Annotated` plus `Inject(token)` when an interface has multiple implementations or a non-class token is required.

## Provider scopes

- `Scope.SINGLETON` is the default and lives until application shutdown.
- `Scope.TRANSIENT` creates a new object per resolution. Cleanup belongs to the owning resolution/application scope.
- `Scope.REQUEST` is available inside `async with app.container.request_context()` and is automatically bound per HTTP request when using `aether-http`. It cannot be retained by a singleton.

## Module visibility

A module can resolve its own providers and exported providers from modules it directly imports. Imported module internals remain private. Re-export a dependency explicitly to pass it through another module. Decorate a module with `@Global()` (or pass `global_module=True`) to make its declared exports visible to every module in the application; prefer ordinary imports.

## Lifecycle hooks

Singleton providers may implement the lifecycle protocols `OnModuleInit`, `OnApplicationBootstrap`, `OnModuleDestroy`, and `OnApplicationShutdown`:

```python
from aether import OnApplicationShutdown, OnModuleInit


class DatabasePool(OnModuleInit, OnApplicationShutdown):
    async def on_module_init(self) -> None:
        await self.connect()

    async def on_application_shutdown(self) -> None:
        await self.disconnect()
```

Hooks run in dependency order during startup and reverse order during shutdown. If a provider also has `aclose()` or `close()`, Aether calls it after lifecycle shutdown hooks.

## Test application and provider overrides

`aether-testing` is a separate distribution. Use it to start the same module graph with a fake provider:

```python
from aether import Provider
from aether_testing import TestApplication


test_app = TestApplication(AppModule)
test_app.override(
    PAYMENT_GATEWAY,
    Provider(provide=PAYMENT_GATEWAY, use_value=FakePaymentGateway()),
)

async with test_app as running_app:
    checkout = await running_app.resolve(CheckoutService)
    result = await checkout.checkout(500)
```

An unqualified override must match exactly one provider in the module graph. Pass `module=SomeModule` when the same token is declared in multiple modules. Set overrides before entering the test application.

## HTTP package and asyncio

The HTTP integration is the separate `aether-http` distribution. It provides controller routing, typed request binding, middleware, guards, interceptors, exception filters, and OpenAPI/Swagger/ReDoc documentation. `asyncio` ships with Python, so application users do not install it. To run an ASGI app over the network, install a server such as Uvicorn with `aether[server]`.

The adapter is an ASGI callable, so a server can load it as the application object:

```python
from aether import Application, Module
from aether_http import ASGIAdapter


@Module()
class AppModule:
    """Root module for the service."""


app = ASGIAdapter(Application.create(AppModule))
```

For example, run `uvicorn service:app` after installing `aether[server]`. See the [HTTP guide](http.md) for controller declarations, API documentation, and request pipeline behavior.

## Run the example

From the workspace root:

```bash
uv sync --all-packages --group dev
uv run python examples/hello_world/main.py
```
