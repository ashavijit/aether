# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""User feature module declaration and dependency boundary."""

from aether import Module

from examples.modular_api.persistence.persistence_module import PersistenceModule
from examples.modular_api.users.users_controller import UsersController
from examples.modular_api.users.users_service import UsersService


@Module(
    imports=[PersistenceModule],
    controllers=[UsersController],
    providers=[UsersService],
    exports=[UsersService],
)
class UsersModule:
    """Own user HTTP and business logic, importing its repository provider."""
