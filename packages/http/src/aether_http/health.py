# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Terminus-style health check indicators and service for Aether."""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Sequence
from typing import Protocol

from aether_http.responses import JSONResponse, Response


class HealthIndicator(Protocol):
    """Structural interface for one readiness or liveness health check."""

    name: str

    def check(self) -> dict[str, object] | Awaitable[dict[str, object]]:
        """Return indicator status details or raise on failure."""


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


__all__ = ["HealthCheckService", "HealthIndicator"]
