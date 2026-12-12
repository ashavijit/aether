# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP endpoints for the user and audit features."""

from __future__ import annotations

from typing import Annotated

from aether import Inject, Injectable, Scope
from aether_http import (
    ApiBearerAuth,
    ApiResponse,
    Body,
    Controller,
    Delete,
    Get,
    HttpCode,
    Param,
    Patch,
    Post,
    Put,
    Query,
    Request,
    UseFilters,
    UseGuards,
    UseInterceptors,
)

from examples.modular_api.common.config_module import AUDIT_LOGGER, AuditLogger
from examples.modular_api.common.pipeline import (
    AdminGuard,
    AuditInterceptor,
    DomainHttpExceptionFilter,
    RequestAuditContext,
)
from examples.modular_api.users.dto.create_user_dto import CreateUserDto
from examples.modular_api.users.dto.patch_user_dto import PatchUserDto
from examples.modular_api.users.dto.update_user_dto import UpdateUserDto
from examples.modular_api.users.entities.user import User
from examples.modular_api.users.users_service import UsersService


@Controller("/users", tags=["users"])
@UseInterceptors(AuditInterceptor)
@UseFilters(DomainHttpExceptionFilter)
class UsersController:
    """Expose user CRUD routes and delegate work to the feature service."""

    def __init__(self, users: UsersService) -> None:
        """Create the controller with its DI-provided user service."""
        self._users = users

    @Get("/")
    async def list_users(
        self,
        search: Annotated[str | None, Query()] = None,
    ) -> list[User]:
        """List all users, optionally filtered by a case-insensitive substring."""
        users = await self._users.list_users()
        if not search:
            return users
        term = search.lower()
        return [
            user
            for user in users
            if term in user.name.lower() or term in user.email.lower()
        ]

    @Get("/{user_id}")
    @ApiResponse(404, description="User not found")
    async def get_user(self, user_id: Annotated[int, Param()]) -> User:
        """Get one user by identifier."""
        return await self._users.get_user(user_id)

    @Post("/")
    async def create_user(self, payload: Annotated[CreateUserDto, Body()]) -> User:
        """Create a user from the request DTO."""
        return await self._users.create_user(payload)

    @Put("/{user_id}")
    @ApiResponse(404, description="User not found")
    async def update_user(
        self,
        user_id: Annotated[int, Param()],
        payload: Annotated[UpdateUserDto, Body()],
    ) -> User:
        """Replace a user's name and email."""
        return await self._users.update_user(user_id, payload)

    @Patch("/{user_id}")
    @HttpCode(200)
    @ApiResponse(404, description="User not found")
    async def patch_user(
        self,
        user_id: Annotated[int, Param()],
        payload: Annotated[PatchUserDto, Body()],
    ) -> User:
        """Partially update a user's name or email."""
        return await self._users.patch_user(user_id, payload)

    @Delete("/{user_id}")
    @ApiResponse(404, description="User not found")
    async def delete_user(self, user_id: Annotated[int, Param()]) -> None:
        """Delete a user and return an empty 204 response."""
        await self._users.delete_user(user_id)


@Injectable(scope=Scope.REQUEST)
@Controller("/audit", tags=["audit"])
@UseGuards(AdminGuard)
@UseFilters(DomainHttpExceptionFilter)
@ApiBearerAuth()
class AuditController:
    """Expose guarded audit events using a request-scoped audit context."""

    def __init__(
        self,
        audit: Annotated[AuditLogger, Inject(AUDIT_LOGGER)],
        context: RequestAuditContext,
    ) -> None:
        """Inject the global audit logger and per-request context."""
        self._audit = audit
        self._context = context

    @Get("/")
    async def list_events(self, request: Request) -> dict[str, object]:
        """Return recorded audit events and the current request path."""
        self._context.request_path = request.path
        return {
            "request_path": self._context.request_path,
            "events": list(self._audit.events),
        }
