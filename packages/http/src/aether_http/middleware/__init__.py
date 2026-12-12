# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP middleware contract and built-in CORS middleware."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Protocol

from aether_http.requests import Request
from aether_http.responses import Response

NextMiddleware = Callable[[], Awaitable[object]]


class HTTPMiddleware(Protocol):
    """Structural contract for middleware registered on an ASGI adapter."""

    async def handle(self, request: Request, next_handler: NextMiddleware) -> Response:
        """Process a request and optionally call the next middleware/route."""
        ...


class CORSMiddleware:
    """Attach Cross-Origin Resource Sharing headers and handle preflight requests."""

    def __init__(
        self,
        *,
        allow_origins: Sequence[str] = ("*",),
        allow_methods: Sequence[str] = (
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "OPTIONS",
        ),
        allow_headers: Sequence[str] = ("*",),
        allow_credentials: bool = False,
    ) -> None:
        """Configure allowed origins, methods, headers, and credentials."""
        self.allow_origins = tuple(allow_origins)
        self.allow_methods = ", ".join(allow_methods)
        self.allow_headers = ", ".join(allow_headers)
        self.allow_credentials = allow_credentials

    async def handle(
        self,
        request: Request,
        next_handler: NextMiddleware,
    ) -> Response:
        """Handle ``OPTIONS`` preflight or append CORS headers to responses."""
        origin = request.headers.get("origin")
        cors_headers = self._cors_headers(origin)
        if request.method == "OPTIONS" and origin is not None:
            return Response(status_code=204, headers=cors_headers)
        result = await next_handler()
        if isinstance(result, Response):
            return Response(
                body=result.body,
                status_code=result.status_code,
                headers=(*result.headers, *cors_headers),
            )
        return Response(status_code=200, headers=cors_headers)

    def _cors_headers(self, origin: str | None) -> tuple[tuple[bytes, bytes], ...]:
        if "*" in self.allow_origins:
            allow_origin = "*"
        elif origin is not None and origin in self.allow_origins:
            allow_origin = origin
        else:
            return ()
        headers: list[tuple[bytes, bytes]] = [
            (b"access-control-allow-origin", allow_origin.encode("latin-1")),
            (b"access-control-allow-methods", self.allow_methods.encode("latin-1")),
            (b"access-control-allow-headers", self.allow_headers.encode("latin-1")),
        ]
        if self.allow_credentials:
            headers.append((b"access-control-allow-credentials", b"true"))
        return tuple(headers)


__all__ = ["CORSMiddleware", "HTTPMiddleware", "NextMiddleware"]
