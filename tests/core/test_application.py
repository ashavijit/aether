# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import unittest

from aether import Application, ApplicationState, Injectable, Module
from aether_core.exceptions import ApplicationStateError, ModuleDefinitionError

events: list[str] = []


@Injectable()
class StartupDependency:
    async def on_module_init(self) -> None:
        events.append("dependency-init")

    async def on_application_shutdown(self) -> None:
        events.append("dependency-shutdown")

    async def close(self) -> None:
        events.append("dependency-close")


@Injectable()
class StartupService:
    def __init__(self, dependency: StartupDependency) -> None:
        self.dependency = dependency

    async def on_module_init(self) -> None:
        events.append("service-init")

    async def on_application_shutdown(self) -> None:
        events.append("service-shutdown")

    async def close(self) -> None:
        events.append("service-close")


@Module(providers=[StartupDependency], exports=[StartupDependency])
class DependencyModule:
    pass


@Module(
    imports=[DependencyModule],
    providers=[StartupService],
    exports=[StartupService],
)
class ApplicationModule:
    pass


@Injectable()
class FailingStartupResource:
    async def on_module_init(self) -> None:
        raise RuntimeError("startup failed")

    async def close(self) -> None:
        events.append("failed-resource-close")


@Module(providers=[FailingStartupResource])
class FailingStartupModule:
    pass


@Module()
class ModuleCycleA:
    pass


@Module(imports=[ModuleCycleA])
class ModuleCycleB:
    pass


ModuleCycleA = Module(imports=[ModuleCycleB])(ModuleCycleA)


class ApplicationTests(unittest.IsolatedAsyncioTestCase):
    async def test_application_requires_start_before_resolve(self) -> None:
        app = Application.create(ApplicationModule)
        with self.assertRaises(ApplicationStateError):
            await app.resolve(StartupService)

    async def test_start_resolve_and_shutdown_follow_dependency_order(self) -> None:
        events.clear()
        app = Application.create(ApplicationModule)

        await app.start()
        self.assertIs(app.state, ApplicationState.RUNNING)
        service = await app.resolve(StartupService)
        same_service = await app.resolve(StartupService)
        dependency = await app.resolve(StartupDependency)
        self.assertIs(service, same_service)
        self.assertIs(service.dependency, dependency)

        await app.close()
        self.assertIs(app.state, ApplicationState.CLOSED)
        self.assertEqual(
            events,
            [
                "dependency-init",
                "service-init",
                "service-shutdown",
                "dependency-shutdown",
                "service-close",
                "dependency-close",
            ],
        )

    async def test_invalid_module_graph_closes_application(self) -> None:
        class UndecoratedModule:
            pass

        @Module(imports=[UndecoratedModule])
        class InvalidRoot:
            pass

        app = Application.create(InvalidRoot)
        with self.assertRaises(ModuleDefinitionError):
            await app.start()
        self.assertIs(app.state, ApplicationState.CLOSED)

    async def test_module_import_cycles_are_rejected(self) -> None:
        app = Application.create(ModuleCycleA)
        with self.assertRaisesRegex(ModuleDefinitionError, "cycle"):
            await app.start()

    async def test_startup_failure_disposes_created_resources(self) -> None:
        events.clear()
        app = Application.create(FailingStartupModule)
        with self.assertRaises(ExceptionGroup):
            await app.start()
        self.assertIs(app.state, ApplicationState.CLOSED)
        self.assertIn("failed-resource-close", events)
