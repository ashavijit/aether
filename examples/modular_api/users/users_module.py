# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""User feature module declaration and dependency boundary."""

from __future__ import annotations

from aether import Module

from examples.modular_api.common.pipeline import (
    AdminGuard,
    AuditInterceptor,
    DomainHttpExceptionFilter,
    RequestAuditContext,
)
from examples.modular_api.persistence.persistence_module import PersistenceModule
from examples.modular_api.users.users_controller import (
    AuditController,
    HealthController,
    UsersController,
)
from examples.modular_api.users.users_service import UsersService


@Module(
    imports=[PersistenceModule],
    controllers=[UsersController, AuditController, HealthController],
    providers=[
        UsersService,
        AdminGuard,
        AuditInterceptor,
        DomainHttpExceptionFilter,
        RequestAuditContext,
    ],
    exports=[UsersService],
)
class UsersModule:
    """Own user HTTP and business logic, importing its repository provider."""
