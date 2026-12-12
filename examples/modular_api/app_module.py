# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Root module for the modular CRUD API."""

from __future__ import annotations

from aether import Module

from examples.modular_api.common.config_module import SharedConfigModule
from examples.modular_api.common.pipeline import RequestLoggingMiddleware
from examples.modular_api.users.users_module import UsersModule


@Module(
    imports=[SharedConfigModule, UsersModule],
    providers=[RequestLoggingMiddleware],
)
class AppModule:
    """Compose the global config and feature modules used by the service."""
