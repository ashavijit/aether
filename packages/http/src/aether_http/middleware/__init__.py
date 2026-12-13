# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP middleware contract and built-in CORS middleware."""

from __future__ import annotations

import gzip
import hashlib
import logging
import mimetypes
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Protocol

from aether_http.requests import Request
from aether_http.responses import Response, StreamingResponse

NextMiddleware = Callable[[], Awaitable[object]]


class HTTPMiddleware(Protocol):
    """Structural contract for middleware registered on an ASGI adapter."""

    async def handle(self, request: Request, next_handler: NextMiddleware) -> Response:
        """Process a request and optionally call the next middleware/route."""
        ...


class CORSMiddleware:
    """Attach Cross-Origin Resource Sharing headers and handle preflight requests."""

    def __init__(
        self,
        *,
        allow_origins: Sequence[str] = ("*",),
        allow_methods: Sequence[str] = (
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "OPTIONS",
        ),
        allow_headers: Sequence[str] = ("*",),
        allow_credentials: bool = False,
        expose_headers: Sequence[str] = (),
        max_age: int | None = None,
    ) -> None:
        """Configure origins, methods, headers, credentials, and cache max age."""
        self.allow_origins = tuple(allow_origins)
        self.allow_methods = ", ".join(allow_methods)
        self.allow_headers = ", ".join(allow_headers)
        self.allow_credentials = allow_credentials
        self.expose_headers = ", ".join(expose_headers)
        self.max_age = max_age

    async def handle(
        self,
        request: Request,
        next_handler: NextMiddleware,
    ) -> Response | StreamingResponse:
        """Handle ``OPTIONS`` preflight or append CORS headers to responses."""
        origin = request.headers.get("origin")
        cors_headers = self._cors_headers(origin)
        if request.method == "OPTIONS" and origin is not None:
            return Response(status_code=204, headers=cors_headers)
        result = await next_handler()
        if isinstance(result, StreamingResponse):
            return StreamingResponse(
                content=result.content,
                status_code=result.status_code,
                media_type=result.media_type,
                headers=(*result.headers, *cors_headers),
            )
        if isinstance(result, Response):
            return Response(
                body=result.body,
                status_code=result.status_code,
                headers=(*result.headers, *cors_headers),
            )
        return Response(status_code=200, headers=cors_headers)

    def _cors_headers(self, origin: str | None) -> tuple[tuple[bytes, bytes], ...]:
        if "*" in self.allow_origins:
            allow_origin = "*"
        elif origin is not None and origin in self.allow_origins:
            allow_origin = origin
        else:
            return ()
        headers: list[tuple[bytes, bytes]] = [
            (b"access-control-allow-origin", allow_origin.encode("latin-1")),
            (b"access-control-allow-methods", self.allow_methods.encode("latin-1")),
            (b"access-control-allow-headers", self.allow_headers.encode("latin-1")),
        ]
        if self.allow_credentials:
            headers.append((b"access-control-allow-credentials", b"true"))
        if self.expose_headers:
            headers.append(
                (
                    b"access-control-expose-headers",
                    self.expose_headers.encode("latin-1"),
                )
            )
        if self.max_age is not None:
            headers.append(
                (b"access-control-max-age", str(self.max_age).encode("latin-1"))
            )
        return tuple(headers)


class RequestIdMiddleware:
    """Attach or propagate ``X-Request-Id`` and store it on ``request.state``."""

    def __init__(self, *, header_name: str = "x-request-id") -> None:
        """Configure the correlation header name."""
        self.header_name = header_name.lower()

    async def handle(
        self,
        request: Request,
        next_handler: NextMiddleware,
    ) -> Response | StreamingResponse:
        """Populate ``request.state['request_id']`` and echo the response header."""
        request_id = request.headers.get(self.header_name) or uuid.uuid4().hex
        request.state["request_id"] = request_id
        result = await next_handler()
        header = (self.header_name.encode("latin-1"), request_id.encode("latin-1"))
        if isinstance(result, StreamingResponse):
            return StreamingResponse(
                content=result.content,
                status_code=result.status_code,
                media_type=result.media_type,
                headers=(*result.headers, header),
            )
        if isinstance(result, Response):
            return Response(
                body=result.body,
                status_code=result.status_code,
                headers=(*result.headers, header),
            )
        return Response(status_code=200, headers=(header,))


class LoggingMiddleware:
    """Log HTTP method, path, status code, and duration in milliseconds."""

    def __init__(self, *, logger_name: str = "aether.http.access") -> None:
        """Bind a standard library logger for access logs."""
        self._logger = logging.getLogger(logger_name)

    async def handle(
        self,
        request: Request,
        next_handler: NextMiddleware,
    ) -> Response | StreamingResponse:
        """Measure request duration and emit an access log record."""
        t0 = time.perf_counter()
        result = await next_handler()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        status = (
            result.status_code
            if isinstance(result, (Response, StreamingResponse))
            else 200
        )
        self._logger.info(
            "%s %s -> %d (%.2f ms)",
            request.method,
            request.path,
            status,
            elapsed_ms,
        )
        if isinstance(result, (Response, StreamingResponse)):
            return result
        return Response(status_code=status)


class CompressionMiddleware:
    """Gzip-compress buffered responses when ``Accept-Encoding: gzip`` is sent."""

    def __init__(self, *, minimum_size: int = 512, compresslevel: int = 6) -> None:
        """Configure minimum payload size and gzip compression level."""
        self.minimum_size = minimum_size
        self.compresslevel = compresslevel

    async def handle(
        self,
        request: Request,
        next_handler: NextMiddleware,
    ) -> Response | StreamingResponse:
        """Compress ``Response`` bodies larger than ``minimum_size``."""
        result = await next_handler()
        if isinstance(result, StreamingResponse):
            return result
        if not isinstance(result, Response):
            return Response(status_code=200)
        accept = request.headers.get("accept-encoding", "")
        if "gzip" not in accept.lower() or len(result.body) < self.minimum_size:
            return result
        if any(name.lower() == b"content-encoding" for name, _ in result.headers):
            return result
        compressed = gzip.compress(result.body, compresslevel=self.compresslevel)
        filtered_headers = tuple(
            (name, value)
            for name, value in result.headers
            if name.lower() != b"content-length"
        )
        return Response(
            body=compressed,
            status_code=result.status_code,
            headers=(
                *filtered_headers,
                (b"content-encoding", b"gzip"),
                (b"vary", b"Accept-Encoding"),
            ),
        )


class StaticFilesMiddleware:
    """Serve static files from ``directory`` under ``prefix`` with path safety."""

    def __init__(self, directory: str | Path, *, prefix: str = "/static") -> None:
        """Configure the root directory and URL prefix for static assets."""
        self.root = Path(directory).resolve()
        stripped = prefix.strip("/")
        self.prefix = f"/{stripped}" if stripped else "/static"

    async def handle(
        self,
        request: Request,
        next_handler: NextMiddleware,
    ) -> Response | StreamingResponse:
        """Serve matching ``GET``/``HEAD`` files or delegate to ``next_handler``."""
        if request.method not in {"GET", "HEAD"} or not request.path.startswith(
            f"{self.prefix}/"
        ):
            result = await next_handler()
            if isinstance(result, (Response, StreamingResponse)):
                return result
            return Response(status_code=200)
        relative = request.path[len(self.prefix) + 1 :]
        candidate = (self.root / relative).resolve()
        if not candidate.is_relative_to(self.root) or not candidate.is_file():
            return Response(body=b"Not Found", status_code=404)
        media_type, _ = mimetypes.guess_type(candidate.name)
        content_type = (media_type or "application/octet-stream").encode("latin-1")
        return Response(
            body=candidate.read_bytes(),
            status_code=200,
            headers=((b"content-type", content_type),),
        )


class ETagMiddleware:
    """Attach SHA-256 ``ETag`` headers and honor ``If-None-Match`` with HTTP 304."""

    async def handle(
        self,
        request: Request,
        next_handler: NextMiddleware,
    ) -> Response | StreamingResponse:
        """Compute ``ETag`` for ``GET``/``HEAD`` 2xx responses and handle 304 checks."""
        result = await next_handler()
        if isinstance(result, StreamingResponse):
            return result
        if not isinstance(result, Response):
            return Response(status_code=200)
        if request.method not in {"GET", "HEAD"} or not (
            200 <= result.status_code < 300
        ):
            return result
        etag = f'"{hashlib.sha256(result.body).hexdigest()[:32]}"'
        etag_bytes = etag.encode("latin-1")
        if_none_match = request.headers.get("if-none-match")
        if if_none_match is not None and (
            if_none_match.strip() == etag or if_none_match.strip() == "*"
        ):
            return Response(
                body=b"",
                status_code=304,
                headers=(*result.headers, (b"etag", etag_bytes)),
            )
        return Response(
            body=result.body,
            status_code=result.status_code,
            headers=(*result.headers, (b"etag", etag_bytes)),
        )


__all__ = [
    "CORSMiddleware",
    "CompressionMiddleware",
    "ETagMiddleware",
    "HTTPMiddleware",
    "LoggingMiddleware",
    "NextMiddleware",
    "RequestIdMiddleware",
    "StaticFilesMiddleware",
]
