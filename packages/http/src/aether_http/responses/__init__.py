# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP response values and standard JSON/text response helpers."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, is_dataclass
from enum import Enum


@dataclass(frozen=True, slots=True)
class Response:
    """An HTTP status, encoded body, and response headers."""

    body: bytes = b""
    status_code: int = 200
    headers: tuple[tuple[bytes, bytes], ...] = ()


def JSONResponse(
    content: object,
    *,
    status_code: int = 200,
    headers: tuple[tuple[bytes, bytes], ...] = (),
) -> Response:
    """Encode JSON content and return a response with the JSON media type."""
    response_headers = ((b"content-type", b"application/json; charset=utf-8"), *headers)
    return Response(
        body=json.dumps(content, default=_json_default).encode("utf-8"),
        status_code=status_code,
        headers=response_headers,
    )


def TextResponse(
    content: str,
    *,
    status_code: int = 200,
    media_type: str = "text/plain; charset=utf-8",
    headers: tuple[tuple[bytes, bytes], ...] = (),
) -> Response:
    """Encode text content and return a response with its media type."""
    response_headers = ((b"content-type", media_type.encode("latin-1")), *headers)
    return Response(
        body=content.encode("utf-8"),
        status_code=status_code,
        headers=response_headers,
    )


def RedirectResponse(
    url: str,
    *,
    status_code: int = 302,
    headers: tuple[tuple[bytes, bytes], ...] = (),
) -> Response:
    """Return an HTTP redirect response pointing to ``url``."""
    response_headers = ((b"location", url.encode("latin-1")), *headers)
    return Response(body=b"", status_code=status_code, headers=response_headers)


def _json_default(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, Enum):
        return value.value
    if hasattr(value, "model_dump"):
        return value.model_dump()
    raise TypeError(f"Value of type {type(value).__name__} is not JSON serializable")


__all__ = ["JSONResponse", "RedirectResponse", "Response", "TextResponse"]
