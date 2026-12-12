# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Errors used by the HTTP request pipeline."""


class HTTPException(Exception):
    """An expected HTTP error with a status code and client-safe detail."""

    def __init__(self, status_code: int, detail: str) -> None:
        """Create an HTTP error response description."""
        super().__init__(detail)
        if not 400 <= status_code <= 599:
            raise ValueError("HTTPException status_code must be between 400 and 599")
        self.status_code = status_code
        self.detail = detail


class RequestValidationError(HTTPException):
    """Raised when path, query, header, or body data fails type conversion."""

    def __init__(self, detail: str) -> None:
        """Create an HTTP 422 request validation error."""
        super().__init__(422, detail)
