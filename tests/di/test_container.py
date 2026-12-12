# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import unittest
from typing import Annotated

from aether import (
    Application,
    Inject,
    Injectable,
    Module,
    Provider,
    Scope,
    Token,
)
from aether_di.exceptions import (
    CircularDependencyError,
    ModuleVisibilityError,
    ScopeError,
)

CONFIG = Token[str]("config")
CONFIG_ALIAS = Token[str]("config_alias")


@Injectable()
class Service:
    def __init__(self, config: str) -> None:
        self.config = config


@Injectable(scope=Scope.TRANSIENT)
class TransientService:
    pass


@Injectable(scope=Scope.REQUEST)
class RequestService:
    pass


@Injectable()
class CaptiveService:
    def __init__(self, request: RequestService) -> None:
        self.request = request


async def create_async_config(value: str) -> str:
    await asyncio.sleep(0)
    return f"async:{value}"


@Injectable()
class ExplicitTokenService:
    def __init__(self, value: Annotated[str, Inject(CONFIG_ALIAS)]) -> None:
        self.value = value


@Module(
    providers=[
        Provider(provide=CONFIG, use_value="test"),
        Provider(provide=CONFIG_ALIAS, use_existing=CONFIG),
        Provider(provide=str, use_factory=create_async_config, inject=[CONFIG_ALIAS]),
        Service,
        ExplicitTokenService,
        TransientService,
        RequestService,
    ],
    exports=[Service, ExplicitTokenService, TransientService, RequestService, str],
)
class ContainerModule:
    pass


@Injectable()
class PrivateService:
    pass


@Injectable()
class LeakingService:
    def __init__(self, service: PrivateService) -> None:
        self.service = service


@Module(providers=[PrivateService])
class PrivateDependencyModule:
    pass


@Module(imports=[PrivateDependencyModule], providers=[LeakingService])
class PrivateImportRoot:
    pass


@Injectable()
class CircularA:
    def __init__(self, other: CircularB) -> None:
        self.other = other


@Injectable()
class CircularB:
    def __init__(self, other: CircularA) -> None:
        self.other = other


@Module(providers=[CircularA, CircularB])
class CircularModule:
    pass


@Module(providers=[CaptiveService, RequestService])
class CaptiveModule:
    pass


class ContainerTests(unittest.IsolatedAsyncioTestCase):
    async def test_class_value_factory_and_alias_providers_resolve(self) -> None:
        app = Application.create(ContainerModule)
        await app.start()
        try:
            service = await app.resolve(Service)
            generated = await app.resolve(str)
            explicit = await app.resolve(ExplicitTokenService)
            self.assertEqual(service.config, "async:test")
            self.assertEqual(generated, "async:test")
            self.assertEqual(explicit.value, "test")
        finally:
            await app.close()

    async def test_transient_and_request_scopes_have_distinct_lifetimes(self) -> None:
        app = Application.create(ContainerModule)
        await app.start()
        try:
            transient_a = await app.resolve(TransientService)
            transient_b = await app.resolve(TransientService)
            self.assertIsNot(transient_a, transient_b)

            with self.assertRaises(ScopeError):
                await app.resolve(RequestService)

            async with app.container.request_context():
                request_a = await app.resolve(RequestService)
                request_b = await app.resolve(RequestService)
                self.assertIs(request_a, request_b)

            async with app.container.request_context():
                request_c = await app.resolve(RequestService)
                self.assertIsNot(request_c, request_a)
        finally:
            await app.close()

    async def test_private_import_is_rejected(self) -> None:
        app = Application.create(PrivateImportRoot)
        with self.assertRaises(ModuleVisibilityError):
            await app.start()

    async def test_circular_dependencies_are_rejected_before_creation(self) -> None:
        app = Application.create(CircularModule)
        with self.assertRaises(CircularDependencyError):
            await app.start()

    async def test_singleton_cannot_capture_request_dependency(self) -> None:
        app = Application.create(CaptiveModule)
        with self.assertRaises(ScopeError):
            await app.start()
