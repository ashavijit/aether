# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""User operations between HTTP controllers and persistence providers."""

from __future__ import annotations

from aether import Injectable
from aether_http import HTTPException

from examples.modular_api.persistence.repositories.user_repository import (
    UserRepository,
)
from examples.modular_api.users.dto.create_user_dto import CreateUserDto
from examples.modular_api.users.dto.patch_user_dto import PatchUserDto
from examples.modular_api.users.dto.update_user_dto import UpdateUserDto
from examples.modular_api.users.entities.user import User


@Injectable()
class UsersService:
    """Implement CRUD rules and translate missing records into HTTP errors."""

    def __init__(self, repository: UserRepository) -> None:
        """Create the service with its module-exported repository dependency."""
        self._repository = repository

    async def list_users(self) -> list[User]:
        """Return all users from the repository."""
        return await self._repository.list()

    async def get_user(self, user_id: int) -> User:
        """Return one user or raise an HTTP 404 error."""
        user = await self._repository.get(user_id)
        if user is None:
            raise HTTPException(404, f"User {user_id} was not found")
        return user

    async def create_user(self, payload: CreateUserDto) -> User:
        """Create a user from its DTO."""
        return await self._repository.create(name=payload.name, email=payload.email)

    async def update_user(self, user_id: int, payload: UpdateUserDto) -> User:
        """Replace a user's editable fields, or raise HTTP 404."""
        await self.get_user(user_id)
        return await self._repository.replace(
            user_id,
            name=payload.name,
            email=payload.email,
        )

    async def patch_user(self, user_id: int, payload: PatchUserDto) -> User:
        """Partially update a user's fields, or raise HTTP 404."""
        await self.get_user(user_id)
        return await self._repository.patch(
            user_id,
            name=payload.name,
            email=payload.email,
        )

    async def delete_user(self, user_id: int) -> None:
        """Delete a user after confirming that it exists."""
        await self.get_user(user_id)
        await self._repository.delete(user_id)
