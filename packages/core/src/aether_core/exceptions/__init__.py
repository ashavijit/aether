# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
class AetherError(RuntimeError):
    """Base error raised by the Aether application runtime."""


class ApplicationStateError(AetherError):
    """Raised when an application operation is invalid for its current state."""


class ModuleDefinitionError(AetherError):
    """Raised for invalid module declarations or dependency graphs."""
