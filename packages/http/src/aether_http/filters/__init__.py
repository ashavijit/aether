# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Exception-filter contract and catch decorator."""

from __future__ import annotations

from typing import Protocol

from aether_http.requests import Request
from aether_http.responses import Response


class ExceptionFilter(Protocol):
    """Structural contract for controller exception filters."""

    async def catch(self, error: Exception, request: Request) -> Response:
        """Convert a matching exception into an HTTP response."""
        ...


__all__ = ["ExceptionFilter"]
