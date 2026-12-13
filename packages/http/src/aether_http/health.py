# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Terminus-style health check indicators and service for Aether."""

from __future__ import annotations

import inspect
import resource
import shutil
import sys
from collections.abc import Awaitable, Sequence
from pathlib import Path
from typing import Protocol

from aether_http.responses import JSONResponse, Response


class HealthIndicator(Protocol):
    """Structural interface for one readiness or liveness health check."""

    name: str

    def check(self) -> dict[str, object] | Awaitable[dict[str, object]]:
        """Return indicator status details or raise on failure."""
        ...


class HealthCheckService:
    """Aggregate one or more ``HealthIndicator`` checks into HTTP 200/503."""

    def __init__(self, indicators: Sequence[HealthIndicator] = ()) -> None:
        """Initialize the service with optional initial health indicators."""
        self._indicators: list[HealthIndicator] = list(indicators)

    def register(self, indicator: HealthIndicator) -> None:
        """Register an additional ``HealthIndicator``."""
        self._indicators.append(indicator)

    async def check(self) -> Response:
        """Run all indicators and return HTTP 200 when healthy or 503 otherwise."""
        details: dict[str, object] = {}
        healthy = True
        for indicator in self._indicators:
            try:
                raw = indicator.check()
                result = await raw if inspect.isawaitable(raw) else raw
                details[indicator.name] = result
                if result.get("status") == "down":
                    healthy = False
            except Exception as error:
                healthy = False
                details[indicator.name] = {"status": "down", "error": str(error)}
        status_code = 200 if healthy else 503
        return JSONResponse(
            {"status": "ok" if healthy else "error", "details": details},
            status_code=status_code,
        )


class MemoryHealthIndicator:
    """Health indicator checking process resident set size against a threshold."""

    def __init__(
        self,
        name: str = "memory",
        *,
        max_rss_bytes: int = 1024 * 1024 * 1024,
    ) -> None:
        """Configure the memory health check.

        Args:
            name: Indicator key reported in health check details.
            max_rss_bytes: Maximum allowed resident set size in bytes.
        """
        if max_rss_bytes <= 0:
            raise ValueError("max_rss_bytes must be positive")
        self.name = name
        self._max_rss_bytes = max_rss_bytes

    def check(self) -> dict[str, object]:
        """Return memory usage status and ``up``/``down`` indicator."""
        raw_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        rss_bytes = raw_rss if sys.platform == "darwin" else raw_rss * 1024
        status = "up" if rss_bytes <= self._max_rss_bytes else "down"
        return {
            "status": status,
            "rss_bytes": rss_bytes,
            "max_rss_bytes": self._max_rss_bytes,
        }


class DiskHealthIndicator:
    """Health indicator checking available disk space on a filesystem path."""

    def __init__(
        self,
        name: str = "disk",
        *,
        path: str | Path = ".",
        min_free_bytes: int = 10 * 1024 * 1024,
    ) -> None:
        """Configure the disk space health check.

        Args:
            name: Indicator key reported in health check details.
            path: Filesystem path to inspect via ``shutil.disk_usage``.
            min_free_bytes: Minimum required free bytes for ``up`` status.
        """
        if min_free_bytes < 0:
            raise ValueError("min_free_bytes must be non-negative")
        self.name = name
        self._path = Path(path)
        self._min_free_bytes = min_free_bytes

    def check(self) -> dict[str, object]:
        """Return disk usage statistics and ``up``/``down`` indicator."""
        usage = shutil.disk_usage(self._path)
        status = "up" if usage.free >= self._min_free_bytes else "down"
        return {
            "status": status,
            "free_bytes": usage.free,
            "total_bytes": usage.total,
            "min_free_bytes": self._min_free_bytes,
        }


__all__ = [
    "DiskHealthIndicator",
    "HealthCheckService",
    "HealthIndicator",
    "MemoryHealthIndicator",
]
