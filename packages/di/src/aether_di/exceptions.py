# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations


class DependencyError(RuntimeError):
    """Base error raised while validating or resolving dependencies."""


class ProviderNotFoundError(DependencyError):
    """Raised when a token is not visible from the requesting module."""


class ModuleVisibilityError(ProviderNotFoundError):
    """Raised when a provider exists but is not exported to the requester."""


class DuplicateProviderError(DependencyError):
    """Raised when a module has more than one provider for the same token."""


class CircularDependencyError(DependencyError):
    """Raised when provider construction contains a dependency cycle."""


class ScopeError(DependencyError):
    """Raised for an invalid scope or a missing request context."""


class ContainerClosedError(DependencyError):
    """Raised when resolution is attempted after container shutdown."""
