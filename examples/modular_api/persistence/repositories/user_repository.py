# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""In-memory repository used by the modular API example."""

from __future__ import annotations

from aether import Injectable

from examples.modular_api.users.entities.user import User


@Injectable()
class UserRepository:
    """Keep user records in memory for one application lifetime."""

    def __init__(self) -> None:
        """Initialize an empty repository with identifiers starting at one."""
        self._users: dict[int, User] = {}
        self._next_id = 1

    async def list(self) -> list[User]:
        """Return all stored users in identifier order."""
        return [self._users[key] for key in sorted(self._users)]

    async def get(self, user_id: int) -> User | None:
        """Return one stored user, or ``None`` when it does not exist."""
        return self._users.get(user_id)

    async def create(self, *, name: str, email: str) -> User:
        """Create a user record from its domain fields."""
        user = User(id=self._next_id, name=name, email=email)
        self._users[user.id] = user
        self._next_id += 1
        return user

    async def replace(self, user_id: int, *, name: str, email: str) -> User:
        """Replace editable domain fields for an existing user."""
        user = User(id=user_id, name=name, email=email)
        self._users[user.id] = user
        return user

    async def patch(
        self,
        user_id: int,
        *,
        name: str | None = None,
        email: str | None = None,
    ) -> User:
        """Partially update editable fields on an existing user."""
        existing = self._users[user_id]
        updated = User(
            id=user_id,
            name=name if name is not None else existing.name,
            email=email if email is not None else existing.email,
        )
        self._users[user_id] = updated
        return updated

    async def delete(self, user_id: int) -> None:
        """Remove a user record from the repository."""
        del self._users[user_id]

    async def on_module_destroy(self) -> None:
        """Clear in-memory records on application shutdown."""
        self._users.clear()
