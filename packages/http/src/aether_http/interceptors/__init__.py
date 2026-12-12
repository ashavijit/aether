# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Interceptor contract for wrapping controller execution."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

from aether_http.requests import Request

NextHandler = Callable[[], Awaitable[object]]


class Interceptor(Protocol):
    """Structural contract for before/after controller execution hooks."""

    async def intercept(self, request: Request, next_handler: NextHandler) -> object:
        """Wrap the next execution step and return its result."""
        ...


__all__ = ["Interceptor", "NextHandler"]
