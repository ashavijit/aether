# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
__version__ = "0.1.0"

from aether_di.container import Container
from aether_di.exceptions import (
    CircularDependencyError,
    ContainerClosedError,
    DependencyError,
    DuplicateProviderError,
    ModuleVisibilityError,
    ProviderNotFoundError,
    ScopeError,
)
from aether_di.graph import ModuleSpec
from aether_di.providers import Injectable, Provider, Scope
from aether_di.tokens import Inject, Token

__all__ = [
    "__version__",
    "CircularDependencyError",
    "Container",
    "ContainerClosedError",
    "DependencyError",
    "DuplicateProviderError",
    "Inject",
    "Injectable",
    "ModuleSpec",
    "ModuleVisibilityError",
    "Provider",
    "ProviderNotFoundError",
    "Scope",
    "ScopeError",
    "Token",
]
