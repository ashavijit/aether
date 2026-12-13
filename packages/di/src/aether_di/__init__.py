# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
__version__ = "0.1.2"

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
from aether_di.tokens import ForwardRef, Inject, Optional, Token, forward_ref

__all__ = [
    "__version__",
    "CircularDependencyError",
    "Container",
    "ContainerClosedError",
    "DependencyError",
    "DuplicateProviderError",
    "ForwardRef",
    "Inject",
    "Injectable",
    "ModuleSpec",
    "ModuleVisibilityError",
    "Optional",
    "Provider",
    "ProviderNotFoundError",
    "Scope",
    "ScopeError",
    "Token",
    "forward_ref",
]
