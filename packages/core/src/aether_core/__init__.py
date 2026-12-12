# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
__version__ = "0.1.0"

from aether_core.application import Application, ApplicationState
from aether_core.exceptions import (
    AetherError,
    ApplicationStateError,
    ModuleDefinitionError,
)
from aether_core.lifecycle import (
    OnApplicationBootstrap,
    OnApplicationShutdown,
    OnModuleDestroy,
    OnModuleInit,
)
from aether_core.metadata import Global, Module, ModuleMetadata, module_metadata
from aether_core.modules import ModuleGraph, build_module_graph

__all__ = [
    "__version__",
    "AetherError",
    "Application",
    "ApplicationState",
    "ApplicationStateError",
    "Global",
    "Module",
    "ModuleDefinitionError",
    "ModuleGraph",
    "ModuleMetadata",
    "OnApplicationBootstrap",
    "OnApplicationShutdown",
    "OnModuleDestroy",
    "OnModuleInit",
    "build_module_graph",
    "module_metadata",
]
