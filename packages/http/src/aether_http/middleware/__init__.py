# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP middleware contract for request/response wrapping."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

from aether_http.requests import Request
from aether_http.responses import Response

NextMiddleware = Callable[[], Awaitable[object]]


class HTTPMiddleware(Protocol):
    """Structural contract for middleware registered on an ASGI adapter."""

    async def handle(self, request: Request, next_handler: NextMiddleware) -> Response:
        """Process a request and optionally call the next middleware/route."""
        ...


__all__ = ["HTTPMiddleware", "NextMiddleware"]
