# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Errors used by the HTTP request pipeline."""

from __future__ import annotations

from collections.abc import Sequence


class HTTPException(Exception):
    """An expected HTTP error with a status code and client-safe detail."""

    def __init__(self, status_code: int, detail: str) -> None:
        """Create an HTTP error response description."""
        super().__init__(detail)
        if not 400 <= status_code <= 599:
            raise ValueError("HTTPException status_code must be between 400 and 599")
        self.status_code = status_code
        self.detail = detail


class BadRequestException(HTTPException):
    """HTTP 400 Bad Request exception."""

    def __init__(self, detail: str = "Bad Request") -> None:
        """Create an HTTP 400 error."""
        super().__init__(400, detail)


class UnauthorizedException(HTTPException):
    """HTTP 401 Unauthorized exception."""

    def __init__(self, detail: str = "Unauthorized") -> None:
        """Create an HTTP 401 error."""
        super().__init__(401, detail)


class ForbiddenException(HTTPException):
    """HTTP 403 Forbidden exception."""

    def __init__(self, detail: str = "Forbidden") -> None:
        """Create an HTTP 403 error."""
        super().__init__(403, detail)


class NotFoundException(HTTPException):
    """HTTP 404 Not Found exception."""

    def __init__(self, detail: str = "Not Found") -> None:
        """Create an HTTP 404 error."""
        super().__init__(404, detail)


class ConflictException(HTTPException):
    """HTTP 409 Conflict exception."""

    def __init__(self, detail: str = "Conflict") -> None:
        """Create an HTTP 409 error."""
        super().__init__(409, detail)


class RequestValidationError(HTTPException):
    """Raised when path, query, header, or body data fails type conversion."""

    def __init__(
        self,
        detail: str,
        *,
        errors: Sequence[dict[str, object]] = (),
    ) -> None:
        """Create an HTTP 422 request validation error with optional field details."""
        super().__init__(422, detail)
        self.errors: tuple[dict[str, object], ...] = tuple(errors)


class RequestTimeoutException(HTTPException):
    """HTTP 408 Request Timeout exception."""

    def __init__(self, detail: str = "Request Timeout") -> None:
        """Create an HTTP 408 error."""
        super().__init__(408, detail)


class TooManyRequestsException(HTTPException):
    """HTTP 429 Too Many Requests exception."""

    def __init__(self, detail: str = "Too Many Requests") -> None:
        """Create an HTTP 429 error."""
        super().__init__(429, detail)


class InternalServerErrorException(HTTPException):
    """HTTP 500 Internal Server Error exception."""

    def __init__(self, detail: str = "Internal Server Error") -> None:
        """Create an HTTP 500 error."""
        super().__init__(500, detail)


__all__ = [
    "BadRequestException",
    "ConflictException",
    "ForbiddenException",
    "HTTPException",
    "InternalServerErrorException",
    "NotFoundException",
    "RequestTimeoutException",
    "RequestValidationError",
    "TooManyRequestsException",
    "UnauthorizedException",
]
