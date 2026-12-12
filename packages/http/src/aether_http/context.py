# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Execution context passed to guards and interceptors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from aether_http.requests import Request


@dataclass(frozen=True, slots=True)
class HttpArgumentsHost:
    """HTTP transport host exposing the active ``Request``."""

    request: Request

    def get_request(self) -> Request:
        """Return the active HTTP ``Request``."""
        return self.request


@dataclass(frozen=True, slots=True)
class ExecutionContext:
    """Describe the active controller class, handler, and transport host."""

    controller_class: type
    handler: Callable[..., object]
    request: Request

    def get_class(self) -> type:
        """Return the controller class handling the current request."""
        return self.controller_class

    def get_handler(self) -> Callable[..., object]:
        """Return the route handler function handling the current request."""
        return self.handler

    def switch_to_http(self) -> HttpArgumentsHost:
        """Return the HTTP arguments host for this execution context."""
        return HttpArgumentsHost(request=self.request)


__all__ = ["ExecutionContext", "HttpArgumentsHost"]
