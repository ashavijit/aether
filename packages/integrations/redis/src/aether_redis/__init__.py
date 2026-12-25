# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Cache/Redis adapter contracts for Aether."""

from __future__ import annotations

__version__ = "0.1.2"

from aether_redis.store import (
    CacheStore,
    InMemoryCacheStore,
    RedisAsyncioQueueClient,
    RedisCacheStore,
    RedisConfig,
    RedisModule,
)

__all__ = [
    "__version__",
    "CacheStore",
    "InMemoryCacheStore",
    "RedisAsyncioQueueClient",
    "RedisCacheStore",
    "RedisConfig",
    "RedisModule",
]
