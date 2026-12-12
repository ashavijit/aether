# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Nest-like middleware, guards, interceptors, filters, and request-scoped DI."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated

from aether import Inject, Injectable, Scope
from aether_http import (
    Catch,
    HTTPException,
    JSONResponse,
    Middleware,
    Request,
    Response,
)

from examples.modular_api.common.config_module import (
    AUDIT_LOGGER,
    AppSettings,
    AuditLogger,
)


@Injectable(scope=Scope.REQUEST)
class RequestAuditContext:
    """Per-request audit context populated during request execution."""

    def __init__(self) -> None:
        """Initialize request-scoped metadata."""
        self.request_path: str = ""


@Middleware()
class RequestLoggingMiddleware:
    """Record incoming HTTP requests via the global audit logger."""

    def __init__(
        self,
        audit: Annotated[AuditLogger, Inject(AUDIT_LOGGER)],
    ) -> None:
        """Inject the global audit logger."""
        self._audit = audit

    async def handle(
        self,
        request: Request,
        next_handler: Callable[[], Awaitable[object]],
    ) -> object:
        """Log the request method and path before calling the next handler."""
        self._audit.record(f"{request.method} {request.path}")
        return await next_handler()


@Injectable()
class AdminGuard:
    """Guard protecting admin routes using the configured bearer/API token."""

    def __init__(self, settings: AppSettings) -> None:
        """Inject typed application settings."""
        self._settings = settings

    async def can_activate(self, request: Request) -> bool:
        """Authorize requests carrying a matching ``x-admin-token`` header."""
        return request.headers.get("x-admin-token") == self._settings.admin_token


@Injectable()
class AuditInterceptor:
    """Interceptor that records controller execution in the audit log."""

    def __init__(
        self,
        audit: Annotated[AuditLogger, Inject(AUDIT_LOGGER)],
    ) -> None:
        """Inject the global audit logger."""
        self._audit = audit

    async def intercept(
        self,
        request: Request,
        next_handler: Callable[[], Awaitable[object]],
    ) -> object:
        """Wrap route execution and record completion."""
        result = await next_handler()
        self._audit.record(f"handled:{request.method}:{request.path}")
        return result


@Injectable()
@Catch(HTTPException)
class DomainHttpExceptionFilter:
    """Format ``HTTPException`` errors into consistent JSON responses."""

    async def catch(self, error: HTTPException, request: Request) -> Response:
        """Return a JSON error payload preserving status code and detail."""
        return JSONResponse(
            {
                "statusCode": error.status_code,
                "message": error.detail,
                "path": request.path,
            },
            status_code=error.status_code,
        )
