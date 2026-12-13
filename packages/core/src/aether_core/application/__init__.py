# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from enum import StrEnum
from typing import TypeVar, overload

from aether_di import Container, Provider, Token

from aether_core.exceptions import ApplicationStateError
from aether_core.lifecycle import LifecycleEntry, LifecycleManager
from aether_core.modules import ModuleGraph, build_module_graph

T = TypeVar("T")


class ApplicationState(StrEnum):
    """Lifecycle state of an Aether application instance."""

    NEW = "new"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    CLOSED = "closed"


class Application:
    """Compose a root module and manage provider and application lifecycles."""

    def __init__(
        self,
        root_module: type,
        *,
        title: str | None = None,
        version: str | None = None,
        shutdown_timeout: float | None = 10.0,
        provider_overrides: Mapping[tuple[type | None, object], Provider] | None = None,
    ) -> None:
        """Initialize an unstarted application with its root module."""
        if shutdown_timeout is not None and shutdown_timeout <= 0:
            raise ValueError("shutdown_timeout must be greater than zero or None")
        self.root_module = root_module
        self.title = title
        self.version = version
        self.shutdown_timeout = shutdown_timeout
        self.state = ApplicationState.NEW
        self._provider_overrides = dict(provider_overrides or {})
        self._graph: ModuleGraph | None = None
        self._container: Container | None = None
        self._lifecycle: LifecycleManager | None = None

    @classmethod
    def create(
        cls,
        root_module: type,
        *,
        title: str | None = None,
        version: str | None = None,
        shutdown_timeout: float | None = 10.0,
    ) -> Application:
        """Create an unstarted application; call ``await app.start()`` next.

        Args:
            root_module: Entry ``@Module`` class composing the application graph.
            title: Optional application/API title.
            version: Optional application/API semantic version.
            shutdown_timeout: Maximum seconds to wait for shutdown hooks.

        Returns:
            An unstarted ``Application`` in ``ApplicationState.NEW``.
        """
        return cls(
            root_module,
            title=title,
            version=version,
            shutdown_timeout=shutdown_timeout,
        )

    @property
    def is_ready(self) -> bool:
        """Return ``True`` when the application is running and ready to serve."""
        return self.state is ApplicationState.RUNNING

    @property
    def graph(self) -> ModuleGraph:
        """Return the discovered module graph after startup begins."""
        if self._graph is None:
            raise ApplicationStateError("Application modules are not initialized")
        return self._graph

    @property
    def container(self) -> Container:
        """Return the DI container after startup begins."""
        if self._container is None:
            raise ApplicationStateError("Application container is not initialized")
        return self._container

    async def start(self) -> None:
        """Validate modules, create providers, and run startup hooks.

        Raises:
            ApplicationStateError: If the application is not in ``NEW`` state.
            ModuleDefinitionError: If the module graph is invalid or cyclic.
            DependencyError: If DI bindings fail validation.
        """
        if self.state is not ApplicationState.NEW:
            raise ApplicationStateError(
                f"Cannot start application in state {self.state.value!r}"
            )
        self.state = ApplicationState.STARTING
        try:
            self._graph = build_module_graph(self.root_module)
            self._container = Container(
                self.root_module,
                self._graph.di_modules,
                overrides=self._provider_overrides,
            )
            await self._container.validate()
            await self._container.initialize_singletons()
            self._lifecycle = self._make_lifecycle_manager()
            await self._lifecycle.run("on_module_init")
            await self._lifecycle.run("on_application_bootstrap")
            await self._lifecycle.run("on_application_ready")
            self.state = ApplicationState.RUNNING
        except BaseException as error:
            await self._rollback_startup(error)
            raise

    @overload
    async def resolve(self, token: type[T]) -> T:
        """Resolve a class provider while the application is running."""

    @overload
    async def resolve(self, token: Token[T]) -> T:
        """Resolve a typed ``Token`` provider while the application is running."""

    @overload
    async def resolve(self, token: object) -> object:
        """Resolve an arbitrary provider token while the application is running."""

    async def resolve(self, token: object) -> object:
        """Resolve a provider by token while the application is running.

        Args:
            token: Provider class or ``Token`` registered in the root module scope.

        Returns:
            The resolved provider instance.

        Raises:
            ApplicationStateError: If the application is not ``RUNNING``.
        """
        if self.state is not ApplicationState.RUNNING:
            raise ApplicationStateError(
                "Application providers can only be resolved while it is running"
            )
        return await self.container.resolve(token)

    async def close(self) -> None:
        """Run shutdown hooks and dispose resources; repeated calls are safe."""
        if self.state in (ApplicationState.CLOSED, ApplicationState.NEW):
            self.state = ApplicationState.CLOSED
            return
        if self.state is ApplicationState.STOPPING:
            return
        if self.state not in (ApplicationState.RUNNING, ApplicationState.STARTING):
            raise ApplicationStateError(
                f"Cannot close application in state {self.state.value!r}"
            )

        self.state = ApplicationState.STOPPING
        try:
            if self.shutdown_timeout is None:
                await self._shutdown()
            else:
                async with asyncio.timeout(self.shutdown_timeout):
                    await self._shutdown()
        finally:
            self.state = ApplicationState.CLOSED

    async def _shutdown(self) -> None:
        errors: list[Exception] = []
        try:
            if self._lifecycle is not None:
                for hook_name in ("on_application_shutdown", "on_module_destroy"):
                    try:
                        await self._lifecycle.run(hook_name, reverse=True)
                    except Exception as error:
                        errors.append(error)
        finally:
            if self._container is not None:
                try:
                    await self._container.close()
                except Exception as error:
                    errors.append(error)
        if errors:
            raise ExceptionGroup("Errors while shutting down Aether", errors)

    async def _rollback_startup(self, original_error: BaseException) -> None:
        self.state = ApplicationState.STOPPING
        try:
            if self._lifecycle is not None:
                for hook_name in ("on_application_shutdown", "on_module_destroy"):
                    try:
                        await self._lifecycle.run(hook_name, reverse=True)
                    except Exception as cleanup_error:
                        original_error.add_note(
                            f"Startup rollback hook failed: {cleanup_error}"
                        )
            if self._container is not None:
                try:
                    await self._container.close()
                except Exception as cleanup_error:
                    original_error.add_note(
                        f"Startup rollback resource cleanup failed: {cleanup_error}"
                    )
        finally:
            self.state = ApplicationState.CLOSED

    def _make_lifecycle_manager(self) -> LifecycleManager:
        if self._container is None:
            raise ApplicationStateError("Container is not initialized")
        entries = tuple(
            LifecycleEntry(
                module=binding.module,
                binding=binding,
                instance=instance,
            )
            for binding, instance in self._container.created_singletons
        )
        return LifecycleManager(entries)


__all__ = ["Application", "ApplicationState"]
