# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""HTTP middleware contract and built-in CORS middleware."""

from __future__ import annotations

import gzip
import hashlib
import hmac
import logging
import mimetypes
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from aether_http.exceptions import HTTPException
from aether_http.requests import Request
from aether_http.responses import Response, StreamingResponse

NextMiddleware = Callable[[], Awaitable[object]]


class HTTPMiddleware(Protocol):
    """Structural contract for middleware registered on an ASGI adapter."""

    async def handle(self, request: Request, next_handler: NextMiddleware) -> Response:
        """Process a request and optionally call the next middleware/route."""
        ...


@dataclass(frozen=True, slots=True)
class MiddlewareRouteSpec:
    """Target or exclusion specification for ``MiddlewareConsumer``."""

    path: str | None = None
    method: str | None = None
    controller: type | None = None

    def matches(self, request_path: str, request_method: str) -> bool:
        """Return ``True`` when the request path and method match this spec."""
        if self.method is not None and self.method.upper() != request_method.upper():
            return False
        if self.path is not None:
            target = "/" + self.path.strip("/") if self.path.strip("/") else "/"
            if target == "/":
                return request_path == "/"
            return request_path == target or request_path.startswith(f"{target}/")
        return True


@dataclass(frozen=True, slots=True)
class MiddlewareRegistration:
    """Compiled middleware entry with included and excluded route specs."""

    middlewares: tuple[type | object, ...]
    includes: tuple[MiddlewareRouteSpec, ...]
    excludes: tuple[MiddlewareRouteSpec, ...]


class MiddlewareConfigProxy:
    """Fluent builder returned by ``MiddlewareConsumer.apply(...)``."""

    def __init__(
        self,
        consumer: MiddlewareConsumer,
        middlewares: tuple[type | object, ...],
    ) -> None:
        """Bind a consumer and middleware tuple to configure routes/exclusions."""
        self._consumer = consumer
        self._middlewares = middlewares
        self._excludes: list[MiddlewareRouteSpec] = []

    def exclude(self, *routes: str | MiddlewareRouteSpec) -> MiddlewareConfigProxy:
        """Exclude one or more paths or ``MiddlewareRouteSpec`` entries."""
        for route in routes:
            self._excludes.append(_normalize_route_spec(route))
        return self

    def for_routes(
        self, *routes: str | type | MiddlewareRouteSpec
    ) -> MiddlewareConsumer:
        """Bind the middleware to controllers, path prefixes, or route specs."""
        includes = tuple(_normalize_route_spec(route) for route in routes)
        self._consumer.add_registration(
            MiddlewareRegistration(
                middlewares=self._middlewares,
                includes=includes,
                excludes=tuple(self._excludes),
            )
        )
        return self._consumer


class MiddlewareConsumer:
    """Nest-style consumer passed to ``module.configure(consumer)``."""

    def __init__(self) -> None:
        """Initialize an empty middleware registration list."""
        self.registrations: list[MiddlewareRegistration] = []

    def apply(self, *middlewares: type | object) -> MiddlewareConfigProxy:
        """Select one or more middleware classes or instances to configure."""
        if not middlewares:
            raise ValueError("MiddlewareConsumer.apply requires at least one item")
        return MiddlewareConfigProxy(self, middlewares)

    def add_registration(self, registration: MiddlewareRegistration) -> None:
        """Append a finalized ``MiddlewareRegistration``."""
        self.registrations.append(registration)


def _normalize_route_spec(
    route: str | type | MiddlewareRouteSpec,
) -> MiddlewareRouteSpec:
    if isinstance(route, MiddlewareRouteSpec):
        return route
    if isinstance(route, str):
        return MiddlewareRouteSpec(path=route)
    if isinstance(route, type):
        ctrl_meta = getattr(route, "__aether_controller__", None)
        prefix = getattr(ctrl_meta, "prefix", None)
        return MiddlewareRouteSpec(
            path=prefix if isinstance(prefix, str) and prefix else "/",
            controller=route,
        )
    raise TypeError(f"Unsupported middleware route target: {route!r}")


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


class SecurityHeadersMiddleware:
    """Attach Helmet-style HTTP security headers to every response."""

    def __init__(
        self,
        *,
        frame_options: str = "DENY",
        referrer_policy: str = "no-referrer",
        content_security_policy: str | None = None,
        hsts_max_age: int | None = 31536000,
    ) -> None:
        """Configure standard HTTP security headers."""
        headers: list[tuple[bytes, bytes]] = [
            (b"x-content-type-options", b"nosniff"),
            (b"x-frame-options", frame_options.encode("latin-1")),
            (b"referrer-policy", referrer_policy.encode("latin-1")),
            (b"x-xss-protection", b"0"),
        ]
        if hsts_max_age is not None:
            headers.append(
                (
                    b"strict-transport-security",
                    f"max-age={hsts_max_age}; includeSubDomains".encode("latin-1"),
                )
            )
        if content_security_policy is not None:
            headers.append(
                (
                    b"content-security-policy",
                    content_security_policy.encode("latin-1"),
                )
            )
        self._headers = tuple(headers)

    async def handle(
        self,
        request: Request,
        next_handler: NextMiddleware,
    ) -> Response | StreamingResponse:
        """Append configured security headers to the downstream response."""
        del request
        result = await next_handler()
        if isinstance(result, StreamingResponse):
            return StreamingResponse(
                content=result.content,
                status_code=result.status_code,
                media_type=result.media_type,
                headers=(*result.headers, *self._headers),
            )
        if isinstance(result, Response):
            return Response(
                body=result.body,
                status_code=result.status_code,
                headers=(*result.headers, *self._headers),
            )
        return Response(status_code=200, headers=self._headers)


class CSRFMiddleware:
    """Double-submit cookie CSRF protection for state-changing HTTP requests."""

    def __init__(
        self,
        *,
        cookie_name: str = "csrftoken",
        header_name: str = "x-csrf-token",
        safe_methods: Sequence[str] = ("GET", "HEAD", "OPTIONS", "TRACE"),
    ) -> None:
        """Configure CSRF cookie/header names and safe HTTP methods."""
        self.cookie_name = cookie_name
        self.header_name = header_name.lower()
        self.safe_methods = frozenset(method.upper() for method in safe_methods)

    async def handle(
        self,
        request: Request,
        next_handler: NextMiddleware,
    ) -> Response | StreamingResponse:
        """Issue CSRF cookies on safe methods and verify tokens on unsafe methods."""
        cookie_token = request.cookies.get(self.cookie_name, "")
        if request.method in self.safe_methods:
            result = await next_handler()
            if not cookie_token and isinstance(result, Response):
                issued = secrets.token_urlsafe(24)
                set_cookie = (
                    f"{self.cookie_name}={issued}; Path=/; SameSite=Lax".encode(
                        "latin-1"
                    )
                )
                return Response(
                    body=result.body,
                    status_code=result.status_code,
                    headers=(*result.headers, (b"set-cookie", set_cookie)),
                )
            if isinstance(result, (Response, StreamingResponse)):
                return result
            return Response(status_code=200)

        header_token = request.headers.get(self.header_name, "")
        if (
            not cookie_token
            or not header_token
            or not hmac.compare_digest(cookie_token, header_token)
        ):
            raise HTTPException(403, "Invalid or missing CSRF token")
        result = await next_handler()
        if isinstance(result, (Response, StreamingResponse)):
            return result
        return Response(status_code=200)


__all__ = [
    "CORSMiddleware",
    "CSRFMiddleware",
    "CompressionMiddleware",
    "ETagMiddleware",
    "HTTPMiddleware",
    "LoggingMiddleware",
    "MiddlewareConfigProxy",
    "MiddlewareConsumer",
    "MiddlewareRegistration",
    "MiddlewareRouteSpec",
    "NextMiddleware",
    "RequestIdMiddleware",
    "SecurityHeadersMiddleware",
    "StaticFilesMiddleware",
]
