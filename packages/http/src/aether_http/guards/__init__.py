# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Guard contract and route authorization types."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, TypeVar

from aether_http.context import ExecutionContext
from aether_http.requests import Request

T = TypeVar("T", bound=object)
_PERMISSIONS_ATTR = "__aether_permissions__"


class Guard(Protocol):
    """Structural contract for request authorization providers."""

    async def can_activate(self, request: Request) -> bool:
        """Return whether the request may continue to its controller."""
        ...


def RequirePermissions(*permissions: str) -> Callable[[T], T]:
    """Attach required permission strings to a controller class or route method."""
    cleaned = tuple(item.strip() for item in permissions if item.strip())
    if not cleaned:
        raise ValueError("RequirePermissions requires at least one permission")

    def decorate(target: T) -> T:
        existing = tuple(getattr(target, _PERMISSIONS_ATTR, ()))
        setattr(target, _PERMISSIONS_ATTR, (*existing, *cleaned))
        return target

    return decorate


class PermissionsGuard:
    """Guard enforcing ``@RequirePermissions(...)`` against ``request.state``."""

    def can_activate(self, context: ExecutionContext) -> bool:
        """Return ``True`` when all required permissions are present on the request."""
        class_perms = getattr(context.get_class(), _PERMISSIONS_ATTR, ())
        handler_perms = getattr(context.get_handler(), _PERMISSIONS_ATTR, ())
        required: tuple[str, ...] = (
            *tuple(str(item) for item in class_perms),
            *tuple(str(item) for item in handler_perms),
        )
        if not required:
            return True
        request = context.switch_to_http().get_request()
        raw_granted = request.state.get("permissions", ())
        if isinstance(raw_granted, (list, tuple, set, frozenset)):
            granted = {str(item) for item in raw_granted}
        else:
            granted = set()
        return all(permission in granted for permission in required)


__all__ = ["Guard", "PermissionsGuard", "RequirePermissions"]
