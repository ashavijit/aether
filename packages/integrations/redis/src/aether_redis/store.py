# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Cache/Redis adapter contract, in-memory store, and ``RedisModule``."""

from __future__ import annotations

import importlib
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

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


class _AsyncRedisClient(Protocol):
    async def get(self, key: str) -> object | None: ...
    async def set(self, key: str, value: str, *, px: int | None = None) -> object: ...
    async def delete(self, key: str) -> object: ...
    async def flushdb(self) -> object: ...
    async def rpush(self, key: str, value: str) -> int: ...
    async def lpop(self, key: str) -> object | None: ...
    async def llen(self, key: str) -> int: ...
    async def lrange(self, key: str, start: int, end: int) -> list[object]: ...
    async def script_load(self, script: str) -> str: ...
    async def eval(self, script: str, numkeys: int, *args: str | int) -> object: ...
    async def evalsha(self, sha: str, numkeys: int, *args: str) -> object: ...
    async def aclose(self) -> None: ...


class RedisCacheStore:
    """Async ``CacheStore`` implementation backed by ``redis.asyncio``."""

    def __init__(self, config: RedisConfig) -> None:
        """Configure the Redis client target."""
        self.config = config
        self._client: _AsyncRedisClient | None = None

    async def on_module_init(self) -> None:
        """Open the ``redis.asyncio`` client during module initialization."""
        self._ensure_client()

    def _ensure_client(self) -> _AsyncRedisClient:
        if self._client is not None:
            return self._client
        try:
            redis_async = importlib.import_module("redis.asyncio")
        except ImportError as error:
            raise RuntimeError(
                "Install redis to use RedisCacheStore: "
                'pip install "aether-framework[redis]"'
            ) from error
        from_url = redis_async.from_url
        client: _AsyncRedisClient = from_url(self.config.url, decode_responses=True)
        self._client = client
        return client

    async def get(self, key: str) -> str | None:
        """Return the cached string for ``key`` or ``None``."""
        client = self._ensure_client()
        val = await client.get(key)
        return str(val) if val is not None else None

    async def set(
        self, key: str, value: str, *, ttl_seconds: float | None = None
    ) -> None:
        """Store ``value`` under ``key`` with optional millisecond TTL."""
        client = self._ensure_client()
        if ttl_seconds is not None:
            px = max(1, int(ttl_seconds * 1000))
            await client.set(key, value, px=px)
        else:
            await client.set(key, value)

    async def delete(self, key: str) -> None:
        """Delete ``key`` from Redis."""
        client = self._ensure_client()
        await client.delete(key)

    async def clear(self) -> None:
        """Flush the active Redis database."""
        client = self._ensure_client()
        await client.flushdb()

    async def close(self) -> None:
        """Close the underlying ``redis.asyncio`` connection pool."""
        if self._client is not None:
            client = self._client
            self._client = None
            await client.aclose()


class RedisAsyncioQueueClient:
    """Adapter bridging ``redis.asyncio`` to ``aether_jobs.RedisQueueClient``."""

    def __init__(self, url: str = "redis://localhost:6379/0") -> None:
        """Connect lazily to ``url`` using ``redis.asyncio.from_url``."""
        self.url = url
        self._client: _AsyncRedisClient | None = None

    def _ensure_client(self) -> _AsyncRedisClient:
        if self._client is not None:
            return self._client
        try:
            redis_async = importlib.import_module("redis.asyncio")
        except ImportError as error:
            raise RuntimeError(
                "Install redis to use RedisAsyncioQueueClient: "
                'pip install "aether-framework[redis]"'
            ) from error
        client: _AsyncRedisClient = redis_async.from_url(
            self.url, decode_responses=False
        )
        self._client = client
        return client

    async def rpush(self, key: str, value: str) -> int:
        """Append ``value`` to Redis list ``key``."""
        return int(await self._ensure_client().rpush(key, value))

    async def lpop(self, key: str) -> str | None:
        """Pop the head element of Redis list ``key`` or ``None``."""
        val = await self._ensure_client().lpop(key)
        if isinstance(val, bytes):
            return val.decode("utf-8")
        return str(val) if val is not None else None

    async def llen(self, key: str) -> int:
        """Return the length of Redis list ``key``."""
        return int(await self._ensure_client().llen(key))

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        """Return a slice of elements from Redis list ``key``."""
        items = await self._ensure_client().lrange(key, start, end)
        return [
            item.decode("utf-8") if isinstance(item, bytes) else str(item)
            for item in items
        ]

    async def register_script(self, script: str) -> str:
        """Load Lua ``script`` into Redis and return its SHA-1 digest."""
        return str(await self._ensure_client().script_load(script))

    async def eval(
        self, script: str, numkeys: int, *keys_and_args: str | int
    ) -> object:
        """Evaluate a Lua ``script`` directly on Redis for ``RedisQueueBackend``."""
        return await self._ensure_client().eval(script, numkeys, *keys_and_args)

    async def evalsha(self, sha: str, numkeys: int, *keys_and_args: str) -> object:
        """Execute a cached Lua script by SHA-1 digest."""
        return await self._ensure_client().evalsha(sha, numkeys, *keys_and_args)

    async def close(self) -> None:
        """Close the underlying ``redis.asyncio`` client."""
        if self._client is not None:
            client = self._client
            self._client = None
            await client.aclose()


def _select_cache_store(
    url: str, driver: Literal["auto", "memory", "redis"]
) -> type[InMemoryCacheStore] | type[RedisCacheStore]:
    if driver == "memory" or url.startswith("memory://"):
        return InMemoryCacheStore
    if driver == "redis":
        return RedisCacheStore
    try:
        importlib.import_module("redis.asyncio")
        return RedisCacheStore
    except ImportError:
        return InMemoryCacheStore


@Module()
class RedisModule:
    """Dynamic module registering a ``CacheStore`` provider."""

    @classmethod
    def for_root(
        cls,
        url: str = "redis://localhost:6379/0",
        *,
        driver: Literal["auto", "memory", "redis"] = "auto",
        global_module: bool = False,
    ) -> DynamicModule:
        """Configure ``RedisModule`` with an in-memory or ``redis.asyncio`` store."""
        config = RedisConfig(url=url)
        impl = _select_cache_store(url, driver)
        return DynamicModule(
            module=cls,
            providers=(
                Provider(provide=RedisConfig, use_value=config),
                impl,
                Provider(provide=CacheStore, use_existing=impl),
            ),
            exports=(RedisConfig, impl, CacheStore),
            global_module=global_module,
        )

    @classmethod
    def for_root_async(
        cls,
        *,
        use_factory: Callable[..., object],
        inject: Sequence[object] = (),
        driver: Literal["memory", "redis"] = "memory",
        global_module: bool = False,
    ) -> DynamicModule:
        """Configure ``RedisModule`` asynchronously via a DI factory."""
        impl: type[InMemoryCacheStore] | type[RedisCacheStore] = (
            RedisCacheStore if driver == "redis" else InMemoryCacheStore
        )
        return DynamicModule(
            module=cls,
            providers=(
                Provider(
                    provide=RedisConfig,
                    use_factory=use_factory,
                    inject=tuple(inject),
                ),
                impl,
                Provider(provide=CacheStore, use_existing=impl),
            ),
            exports=(RedisConfig, impl, CacheStore),
            global_module=global_module,
        )


__all__ = [
    "CacheStore",
    "InMemoryCacheStore",
    "RedisAsyncioQueueClient",
    "RedisCacheStore",
    "RedisConfig",
    "RedisModule",
]
