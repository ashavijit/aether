# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Root module for the modular CRUD API."""

from aether import Module

from examples.modular_api.users.users_module import UsersModule


@Module(imports=[UsersModule])
class AppModule:
    """Compose the feature modules used by the example service."""
