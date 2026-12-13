# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Resilience utilities: ``CircuitBreaker`` and async ``Retry``."""

from __future__ import annotations

import asyncio
import functools
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import ParamSpec, TypeVar

from aether_core.exceptions import AetherError

P = ParamSpec("P")
R = TypeVar("R")


class CircuitState(StrEnum):
    """States of a ``CircuitBreaker``."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(AetherError):
    """Raised when calling through an open ``CircuitBreaker``."""


@dataclass(frozen=True, slots=True)
class CircuitBreakerConfig:
    """Threshold and recovery configuration for ``CircuitBreaker``."""

    failure_threshold: int = 5
    recovery_seconds: float = 30.0


class CircuitBreaker:
    """Protect external calls with CLOSED / OPEN / HALF_OPEN state transitions."""

    def __init__(self, config: CircuitBreakerConfig | None = None) -> None:
        """Initialize the circuit breaker with ``config``."""
        self.config = config or CircuitBreakerConfig()
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._opened_at = 0.0

    @property
    def state(self) -> CircuitState:
        """Return the effective circuit state, advancing OPEN -> HALF_OPEN."""
        if (
            self._state is CircuitState.OPEN
            and time.monotonic() - self._opened_at >= self.config.recovery_seconds
        ):
            return CircuitState.HALF_OPEN
        return self._state

    async def call(
        self,
        func: Callable[P, Awaitable[R]],
        *args: P.args,
        **kwargs: P.kwargs,
    ) -> R:
        """Invoke ``func`` when closed/half-open or raise ``CircuitOpenError``."""
        current = self.state
        if current is CircuitState.OPEN:
            raise CircuitOpenError("Circuit breaker is open")
        try:
            result = await func(*args, **kwargs)
        except Exception:
            self._failures += 1
            if (
                current is CircuitState.HALF_OPEN
                or self._failures >= self.config.failure_threshold
            ):
                self._state = CircuitState.OPEN
                self._opened_at = time.monotonic()
            raise
        self._failures = 0
        self._state = CircuitState.CLOSED
        return result


async def retry_async[R](
    func: Callable[[], Awaitable[R]],
    *,
    attempts: int = 3,
    delay_seconds: float = 0.05,
    backoff: float = 2.0,
    exceptions: tuple[type[Exception], ...] = (Exception,),
) -> R:
    """Retry an async zero-argument callable with exponential backoff."""
    if attempts < 1:
        raise ValueError("attempts must be at least 1")
    if delay_seconds < 0:
        raise ValueError("delay_seconds must be non-negative")
    delay = delay_seconds
    for attempt in range(1, attempts + 1):
        try:
            return await func()
        except exceptions:
            if attempt == attempts:
                raise
            await asyncio.sleep(delay)
            delay *= backoff
    raise RuntimeError("Unreachable")


def Retry(
    *,
    attempts: int = 3,
    delay_seconds: float = 0.05,
    backoff: float = 2.0,
    exceptions: tuple[type[Exception], ...] = (Exception,),
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Decorator retrying an async function on transient failures."""

    def decorate(
        func: Callable[P, Awaitable[R]],
    ) -> Callable[P, Awaitable[R]]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            return await retry_async(
                lambda: func(*args, **kwargs),
                attempts=attempts,
                delay_seconds=delay_seconds,
                backoff=backoff,
                exceptions=exceptions,
            )

        return wrapper

    return decorate


def Timeout(
    seconds: float,
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Enforce an ``asyncio.wait_for`` deadline on an async function or method."""
    if seconds <= 0:
        raise ValueError("Timeout seconds must be positive")

    def decorate(
        func: Callable[P, Awaitable[R]],
    ) -> Callable[P, Awaitable[R]]:
        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            return await asyncio.wait_for(func(*args, **kwargs), timeout=seconds)

        return wrapper

    return decorate


def Memoize(
    ttl_seconds: float = 60.0,
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Cache async function or method results in memory for ``ttl_seconds``."""
    if ttl_seconds <= 0:
        raise ValueError("Memoize ttl_seconds must be positive")

    def decorate(
        func: Callable[P, Awaitable[R]],
    ) -> Callable[P, Awaitable[R]]:
        cache: dict[tuple[object, ...], tuple[float, R]] = {}

        @functools.wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            key = (args, tuple(sorted(kwargs.items())))
            now = time.monotonic()
            cached = cache.get(key)
            if cached is not None and now < cached[0]:
                return cached[1]
            result = await func(*args, **kwargs)
            cache[key] = (now + ttl_seconds, result)
            return result

        return wrapper

    return decorate


__all__ = [
    "CircuitBreaker",
    "CircuitBreakerConfig",
    "CircuitOpenError",
    "CircuitState",
    "Memoize",
    "Retry",
    "Timeout",
    "retry_async",
]
