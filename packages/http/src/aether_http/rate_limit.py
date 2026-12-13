# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""In-memory sliding-window HTTP rate-limiting guard."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass

from aether_http.exceptions import TooManyRequestsException
from aether_http.requests import Request


@dataclass(frozen=True, slots=True)
class RateLimitConfig:
    """Rate-limit policy bounds."""

    max_requests: int = 60
    window_seconds: float = 60.0


class RateLimitGuard:
    """Enforce per-client request rate limits, raising HTTP 429 when exceeded."""

    def __init__(self, config: RateLimitConfig) -> None:
        """Initialize rate-limit buckets with ``config``."""
        self.config = config
        self._buckets: dict[str, deque[float]] = {}

    async def can_activate(self, request: Request) -> bool:
        """Allow the request or raise ``TooManyRequestsException`` (429)."""
        client_key = self._client_key(request)
        now = time.monotonic()
        cutoff = now - self.config.window_seconds
        bucket = self._buckets.setdefault(client_key, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.config.max_requests:
            raise TooManyRequestsException(
                f"Rate limit exceeded ({self.config.max_requests} req/"
                f"{self.config.window_seconds}s)"
            )
        bucket.append(now)
        return True

    def _client_key(self, request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",", 1)[0].strip()
        client = request.scope.get("client")
        if isinstance(client, (list, tuple)) and client:
            return str(client[0])
        return "anonymous"


__all__ = ["RateLimitConfig", "RateLimitGuard"]
