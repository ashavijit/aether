# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Interceptor contract and built-in Timeout and Cache interceptors."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Protocol, TypeVar

from aether_http.context import ExecutionContext
from aether_http.exceptions import RequestTimeoutException
from aether_http.requests import Request

NextHandler = Callable[[], Awaitable[object]]
HandlerT = TypeVar("HandlerT", bound=Callable[..., object])

_CACHE_TTL_ATTR = "__aether_cache_ttl__"


class Interceptor(Protocol):
    """Structural contract for before/after controller execution hooks."""

    async def intercept(self, request: Request, next_handler: NextHandler) -> object:
        """Wrap the next execution step and return its result."""
        ...


def CacheTTL(seconds: float) -> Callable[[HandlerT], HandlerT]:
    """Attach a per-route cache TTL in seconds for ``CacheInterceptor``."""

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _CACHE_TTL_ATTR, seconds)
        return handler

    return decorate


class TimeoutInterceptor:
    """Abort route execution with HTTP 408 when ``seconds`` elapses."""

    def __init__(self, seconds: float = 5.0) -> None:
        """Configure the timeout threshold in seconds."""
        if seconds <= 0:
            raise ValueError("Timeout seconds must be positive")
        self.seconds = seconds

    async def intercept(
        self,
        request: Request,
        next_handler: NextHandler,
    ) -> object:
        """Execute ``next_handler`` inside ``asyncio.timeout``."""
        try:
            async with asyncio.timeout(self.seconds):
                return await next_handler()
        except TimeoutError as error:
            raise RequestTimeoutException(
                f"Request timed out after {self.seconds}s"
            ) from error


class CacheInterceptor:
    """In-memory GET response cache honoring ``@CacheTTL`` or default TTL."""

    def __init__(self, *, default_ttl_seconds: float = 30.0) -> None:
        """Configure default cache TTL in seconds."""
        self.default_ttl_seconds = default_ttl_seconds
        self._entries: dict[str, tuple[object, float]] = {}

    async def intercept(
        self,
        context: ExecutionContext,
        next_handler: NextHandler,
    ) -> object:
        """Return cached ``GET`` results when fresh, else compute and store."""
        request = context.switch_to_http().get_request()
        if request.method != "GET":
            return await next_handler()
        key = f"{request.method}:{request.url}"
        now = time.monotonic()
        cached = self._entries.get(key)
        if cached is not None and now < cached[1]:
            return cached[0]
        result = await next_handler()
        ttl = getattr(context.get_handler(), _CACHE_TTL_ATTR, self.default_ttl_seconds)
        ttl_seconds = (
            float(ttl) if isinstance(ttl, (int, float)) else self.default_ttl_seconds
        )
        self._entries[key] = (result, now + ttl_seconds)
        return result


__all__ = [
    "CacheInterceptor",
    "CacheTTL",
    "Interceptor",
    "NextHandler",
    "TimeoutInterceptor",
]
