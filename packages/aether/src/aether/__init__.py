# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Public Aether API for application composition and dependency injection."""

__version__ = "0.1.0"

from aether_core import (
    AetherError,
    Application,
    ApplicationState,
    ApplicationStateError,
    Global,
    Module,
    ModuleDefinitionError,
    OnApplicationBootstrap,
    OnApplicationShutdown,
    OnModuleDestroy,
    OnModuleInit,
)
from aether_di import (
    CircularDependencyError,
    ContainerClosedError,
    DependencyError,
    DuplicateProviderError,
    Inject,
    Injectable,
    ModuleVisibilityError,
    Provider,
    ProviderNotFoundError,
    Scope,
    ScopeError,
    Token,
)

__all__ = [
    "__version__",
    "AetherError",
    "Application",
    "ApplicationState",
    "ApplicationStateError",
    "CircularDependencyError",
    "ContainerClosedError",
    "DependencyError",
    "DuplicateProviderError",
    "Global",
    "Inject",
    "Injectable",
    "Module",
    "ModuleDefinitionError",
    "ModuleVisibilityError",
    "OnApplicationBootstrap",
    "OnApplicationShutdown",
    "OnModuleDestroy",
    "OnModuleInit",
    "Provider",
    "ProviderNotFoundError",
    "Scope",
    "ScopeError",
    "Token",
]
