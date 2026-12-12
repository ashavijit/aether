# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP endpoints for the user feature."""

from __future__ import annotations

from typing import Annotated

from aether_http import (
    ApiResponse,
    Body,
    Controller,
    Delete,
    Get,
    Param,
    Patch,
    Post,
    Put,
)

from examples.modular_api.users.dto.create_user_dto import CreateUserDto
from examples.modular_api.users.dto.patch_user_dto import PatchUserDto
from examples.modular_api.users.dto.update_user_dto import UpdateUserDto
from examples.modular_api.users.entities.user import User
from examples.modular_api.users.users_service import UsersService


@Controller("/users", tags=["users"])
class UsersController:
    """Expose user CRUD routes and delegate work to the feature service."""

    def __init__(self, users: UsersService) -> None:
        """Create the controller with its DI-provided user service."""
        self._users = users

    @Get("/")
    async def list_users(self) -> list[User]:
        """List all users."""
        return await self._users.list_users()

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
    @ApiResponse(404, description="User not found")
    async def patch_user(
        self,
        user_id: Annotated[int, Param()],
        payload: Annotated[PatchUserDto, Body()],
    ) -> User:
        """Partially update a user's name or email."""
        return await self._users.patch_user(user_id, payload)

    @Delete("/{user_id}")
    async def delete_user(self, user_id: Annotated[int, Param()]) -> None:
        """Delete a user and return an empty 204 response."""
        await self._users.delete_user(user_id)
