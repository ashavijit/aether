# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Module that owns and exports example persistence providers."""

from aether import Module

from examples.modular_api.persistence.repositories.user_repository import (
    UserRepository,
)


@Module(providers=[UserRepository], exports=[UserRepository])
class PersistenceModule:
    """Own the in-memory user repository and expose its public provider."""
