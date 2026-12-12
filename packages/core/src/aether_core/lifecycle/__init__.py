# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import inspect
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from aether_di.graph import Binding


class OnModuleInit(Protocol):
    """Lifecycle hook invoked after a module's providers are instantiated."""

    async def on_module_init(self) -> None:
        """Initialize module-scoped resources."""


class OnModuleDestroy(Protocol):
    """Lifecycle hook invoked during shutdown before container disposal."""

    async def on_module_destroy(self) -> None:
        """Release module-scoped resources."""


class OnApplicationBootstrap(Protocol):
    """Lifecycle hook invoked once all modules are initialized."""

    async def on_application_bootstrap(self) -> None:
        """Perform post-initialization application setup."""


class OnApplicationShutdown(Protocol):
    """Lifecycle hook invoked after modules are destroyed on shutdown."""

    async def on_application_shutdown(self) -> None:
        """Perform final application shutdown cleanup."""


@dataclass(frozen=True, slots=True)
class LifecycleEntry:
    """A provider instance paired with the module that owns it."""

    module: type
    binding: Binding
    instance: object


class LifecycleManager:
    """Run provider lifecycle hooks in dependency-safe order."""

    def __init__(self, entries: Sequence[LifecycleEntry]) -> None:
        """Create a lifecycle runner from providers in dependency order."""
        self.entries = tuple(entries)

    async def run(self, hook_name: str, *, reverse: bool = False) -> None:
        """Run one optional hook for each provider, aggregating hook failures."""
        entries = reversed(self.entries) if reverse else self.entries
        errors: list[Exception] = []
        for entry in entries:
            hook = getattr(entry.instance, hook_name, None)
            if hook is None:
                continue
            try:
                result: object = hook()
                if inspect.isawaitable(result):
                    await result
            except Exception as error:
                errors.append(error)
        if errors:
            raise ExceptionGroup(f"Lifecycle hook {hook_name} failed", errors)


__all__ = [
    "LifecycleEntry",
    "LifecycleManager",
    "OnApplicationBootstrap",
    "OnApplicationShutdown",
    "OnModuleDestroy",
    "OnModuleInit",
]
