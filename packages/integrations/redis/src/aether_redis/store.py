# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Cache/Redis adapter contract, in-memory store, and ``RedisModule``."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from aether_core import DynamicModule, Module
from aether_di import Provider


@dataclass(frozen=True, slots=True)
class RedisConfig:
    """Connection configuration for a Redis or cache store."""

    url: str = "redis://localhost:6379/0"


class CacheStore(Protocol):
    """Structural async interface for Redis/cache key-value stores."""

    async def get(self, key: str) -> str | None:
        """Return the cached string for ``key`` or ``None``."""

    async def set(
        self, key: str, value: str, *, ttl_seconds: float | None = None
    ) -> None:
        """Store ``value`` under ``key`` with an optional TTL."""

    async def delete(self, key: str) -> None:
        """Delete ``key`` if present."""

    async def clear(self) -> None:
        """Remove all entries from the store."""

    async def close(self) -> None:
        """Release underlying connections or state."""


class InMemoryCacheStore:
    """In-memory ``CacheStore`` implementation with TTL expiration."""

    def __init__(self, config: RedisConfig) -> None:
        """Initialize the store with ``config``."""
        self.config = config
        self._entries: dict[str, tuple[str, float | None]] = {}

    async def get(self, key: str) -> str | None:
        """Return the cached value if present and unexpired."""
        entry = self._entries.get(key)
        if entry is None:
            return None
        value, expires_at = entry
        if expires_at is not None and time.monotonic() >= expires_at:
            del self._entries[key]
            return None
        return value

    async def set(
        self, key: str, value: str, *, ttl_seconds: float | None = None
    ) -> None:
        """Store ``value`` under ``key`` with an optional TTL in seconds."""
        expires_at = time.monotonic() + ttl_seconds if ttl_seconds is not None else None
        self._entries[key] = (value, expires_at)

    async def delete(self, key: str) -> None:
        """Remove ``key`` from the cache."""
        self._entries.pop(key, None)

    async def clear(self) -> None:
        """Remove all cached entries."""
        self._entries.clear()

    async def close(self) -> None:
        """Clear entries on application shutdown."""
        self._entries.clear()


@Module()
class RedisModule:
    """Dynamic module registering a ``CacheStore`` provider."""

    @classmethod
    def for_root(
        cls,
        url: str = "redis://localhost:6379/0",
        *,
        global_module: bool = False,
    ) -> DynamicModule:
        """Configure ``RedisModule`` with a target URL."""
        config = RedisConfig(url=url)
        return DynamicModule(
            module=cls,
            providers=(
                Provider(provide=RedisConfig, use_value=config),
                InMemoryCacheStore,
                Provider(provide=CacheStore, use_existing=InMemoryCacheStore),
            ),
            exports=(RedisConfig, InMemoryCacheStore, CacheStore),
            global_module=global_module,
        )

    @classmethod
    def for_root_async(
        cls,
        *,
        use_factory: Callable[..., object],
        inject: Sequence[object] = (),
        global_module: bool = False,
    ) -> DynamicModule:
        """Configure ``RedisModule`` asynchronously via a DI factory."""
        return DynamicModule(
            module=cls,
            providers=(
                Provider(
                    provide=RedisConfig,
                    use_factory=use_factory,
                    inject=tuple(inject),
                ),
                InMemoryCacheStore,
                Provider(provide=CacheStore, use_existing=InMemoryCacheStore),
            ),
            exports=(RedisConfig, InMemoryCacheStore, CacheStore),
            global_module=global_module,
        )


__all__ = ["CacheStore", "InMemoryCacheStore", "RedisConfig", "RedisModule"]
