# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Interceptor contract and built-in Timeout and Cache interceptors."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, fields, is_dataclass
from typing import Annotated, Protocol, TypeVar, get_args, get_origin, get_type_hints

from aether_http.context import ExecutionContext
from aether_http.exceptions import HTTPException, RequestTimeoutException
from aether_http.requests import Request

NextHandler = Callable[[], Awaitable[object]]
HandlerT = TypeVar("HandlerT", bound=Callable[..., object])

_CACHE_TTL_ATTR = "__aether_cache_ttl__"
_IDEMPOTENT_TTL_ATTR = "__aether_idempotent_ttl__"
_IDEMPOTENT_HEADER_ATTR = "__aether_idempotent_header__"
_INTERCEPTORS_ATTR = "__aether_interceptors__"


class Interceptor(Protocol):
    """Structural contract for before/after controller execution hooks."""

    async def intercept(self, request: Request, next_handler: NextHandler) -> object:
        """Wrap the next execution step and return its result."""
        ...


def CacheTTL(seconds: float) -> Callable[[HandlerT], HandlerT]:
    """Attach a per-route cache TTL in seconds for ``CacheInterceptor``."""

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _CACHE_TTL_ATTR, seconds)
        return handler

    return decorate


class TimeoutInterceptor:
    """Abort route execution with HTTP 408 when ``seconds`` elapses."""

    def __init__(self, seconds: float = 5.0) -> None:
        """Configure the timeout threshold in seconds."""
        if seconds <= 0:
            raise ValueError("Timeout seconds must be positive")
        self.seconds = seconds

    async def intercept(
        self,
        request: Request,
        next_handler: NextHandler,
    ) -> object:
        """Execute ``next_handler`` inside ``asyncio.timeout``."""
        try:
            async with asyncio.timeout(self.seconds):
                return await next_handler()
        except TimeoutError as error:
            raise RequestTimeoutException(
                f"Request timed out after {self.seconds}s"
            ) from error


class CacheInterceptor:
    """In-memory GET response cache honoring ``@CacheTTL`` or default TTL."""

    def __init__(self, *, default_ttl_seconds: float = 30.0) -> None:
        """Configure default cache TTL in seconds."""
        self.default_ttl_seconds = default_ttl_seconds
        self._entries: dict[str, tuple[object, float]] = {}

    async def intercept(
        self,
        context: ExecutionContext,
        next_handler: NextHandler,
    ) -> object:
        """Return cached ``GET`` results when fresh, else compute and store."""
        request = context.switch_to_http().get_request()
        if request.method != "GET":
            return await next_handler()
        key = f"{request.method}:{request.url}"
        now = time.monotonic()
        cached = self._entries.get(key)
        if cached is not None and now < cached[1]:
            return cached[0]
        result = await next_handler()
        ttl = getattr(context.get_handler(), _CACHE_TTL_ATTR, self.default_ttl_seconds)
        ttl_seconds = (
            float(ttl) if isinstance(ttl, (int, float)) else self.default_ttl_seconds
        )
        self._entries[key] = (result, now + ttl_seconds)
        return result


class FileInterceptor:
    """Validate uploaded multipart files against size and media-type rules."""

    def __init__(
        self,
        field_name: str | None = None,
        *,
        max_bytes: int | None = None,
        allowed_types: Sequence[str] = (),
        required: bool = False,
    ) -> None:
        """Configure multipart file validation constraints."""
        self.field_name = field_name
        self.max_bytes = max_bytes
        self.allowed_types = frozenset(allowed_types)
        self.required = required

    async def intercept(self, request: Request, next_handler: NextHandler) -> object:
        """Validate uploaded files before invoking the route handler."""
        _, files = await request.multipart()
        matched = (
            files.get(self.field_name, [])
            if self.field_name is not None
            else [item for items in files.values() for item in items]
        )
        if self.required and not matched:
            target = self.field_name or "file"
            raise HTTPException(400, f"Missing uploaded file {target!r}")
        for uploaded in matched:
            if self.max_bytes is not None and uploaded.size > self.max_bytes:
                raise HTTPException(
                    413,
                    f"File {uploaded.filename!r} exceeds {self.max_bytes} bytes",
                )
            if self.allowed_types and uploaded.content_type not in self.allowed_types:
                raise HTTPException(
                    415,
                    f"Unsupported media type {uploaded.content_type!r}",
                )
        return await next_handler()


@dataclass(frozen=True, slots=True)
class Exclude:
    """Omit an ``Annotated`` dataclass field during ``ClassSerializerInterceptor``."""


@dataclass(frozen=True, slots=True)
class Expose:
    """Rename an ``Annotated`` dataclass field during ``ClassSerializerInterceptor``."""

    name: str | None = None


@dataclass(frozen=True, slots=True)
class Transform:
    """Transform an ``Annotated`` field value during ``ClassSerializerInterceptor``."""

    func: Callable[[object], object]


class ClassSerializerInterceptor:
    """Serialize dataclasses honoring ``Exclude``, ``Expose``, and ``Transform``."""

    async def intercept(self, request: Request, next_handler: NextHandler) -> object:
        """Transform the handler return value using field serialization metadata."""
        del request
        result = await next_handler()
        return _serialize_object(result)


def _serialize_object(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        cls = type(value)
        hints = get_type_hints(cls, include_extras=True)
        serialized: dict[str, object] = {}
        for item in fields(value):
            annotation = hints.get(item.name)
            metadata = (
                get_args(annotation)[1:] if get_origin(annotation) is Annotated else ()
            )
            if any(isinstance(marker, Exclude) for marker in metadata):
                continue
            output_name = item.name
            field_value: object = getattr(value, item.name)
            for marker in metadata:
                if isinstance(marker, Expose) and marker.name:
                    output_name = marker.name
                elif isinstance(marker, Transform):
                    field_value = marker.func(field_value)
            serialized[output_name] = _serialize_object(field_value)
        return serialized
    if isinstance(value, list):
        return [_serialize_object(item) for item in value]
    if isinstance(value, tuple):
        return [_serialize_object(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize_object(val) for key, val in value.items()}
    return value


class IdempotencyInterceptor:
    """Replay cached responses when clients repeat the same ``Idempotency-Key``."""

    def __init__(
        self,
        *,
        default_ttl_seconds: float = 300.0,
        header_name: str = "idempotency-key",
    ) -> None:
        """Configure default idempotency TTL and lookup header name."""
        self.default_ttl_seconds = default_ttl_seconds
        self.header_name = header_name.lower()
        self._entries: dict[str, tuple[object, float]] = {}

    async def intercept(
        self, context: ExecutionContext, next_handler: NextHandler
    ) -> object:
        """Return a cached outcome for matching idempotency keys or execute once."""
        request = context.switch_to_http().get_request()
        handler = context.get_handler()
        header = str(
            getattr(handler, _IDEMPOTENT_HEADER_ATTR, self.header_name)
        ).lower()
        key_value = request.headers.get(header)
        if not key_value:
            return await next_handler()
        cache_key = f"{request.method}:{request.path}:{key_value}"
        now = time.monotonic()
        cached = self._entries.get(cache_key)
        if cached is not None and now < cached[1]:
            return cached[0]
        result = await next_handler()
        ttl = getattr(handler, _IDEMPOTENT_TTL_ATTR, self.default_ttl_seconds)
        ttl_seconds = (
            float(ttl) if isinstance(ttl, (int, float)) else self.default_ttl_seconds
        )
        self._entries[cache_key] = (result, now + ttl_seconds)
        return result


def Idempotent(
    *,
    ttl_seconds: float = 300.0,
    header_name: str = "idempotency-key",
) -> Callable[[HandlerT], HandlerT]:
    """Make a route handler idempotent per ``Idempotency-Key`` request header."""
    if ttl_seconds <= 0:
        raise ValueError("Idempotent ttl_seconds must be positive")
    interceptor = IdempotencyInterceptor(
        default_ttl_seconds=ttl_seconds, header_name=header_name
    )

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _IDEMPOTENT_TTL_ATTR, ttl_seconds)
        setattr(handler, _IDEMPOTENT_HEADER_ATTR, header_name.lower())
        existing = tuple(getattr(handler, _INTERCEPTORS_ATTR, ()))
        setattr(handler, _INTERCEPTORS_ATTR, (*existing, interceptor))
        return handler

    return decorate


__all__ = [
    "CacheInterceptor",
    "CacheTTL",
    "ClassSerializerInterceptor",
    "Exclude",
    "Expose",
    "FileInterceptor",
    "IdempotencyInterceptor",
    "Idempotent",
    "Interceptor",
    "NextHandler",
    "TimeoutInterceptor",
    "Transform",
]
