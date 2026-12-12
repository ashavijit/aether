# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Guard contract and route authorization types."""

from __future__ import annotations

from typing import Protocol

from aether_http.requests import Request


class Guard(Protocol):
    """Structural contract for request authorization providers."""

    async def can_activate(self, request: Request) -> bool:
        """Return whether the request may continue to its controller."""
        ...


__all__ = ["Guard"]
