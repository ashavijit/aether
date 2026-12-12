# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Controller declaration decorators and immutable route metadata."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T", bound=type)
Handler = Callable[..., object]


@dataclass(frozen=True, slots=True)
class ControllerMetadata:
    """HTTP prefix and OpenAPI tags attached to a controller class."""

    prefix: str
    tags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ResponseMetadata:
    """Documented response status, description, and optional schema model."""

    status_code: int
    description: str
    model: object | None = None


@dataclass(frozen=True, slots=True)
class RouteMetadata:
    """HTTP method and route-level behavior for a controller method."""

    method: str
    path: str
    summary: str | None = None
    operation_id: str | None = None
    status_code: int = 200
    responses: tuple[ResponseMetadata, ...] = ()


def Controller(
    prefix: str = "",
    *,
    tags: Sequence[str] | None = None,
) -> Callable[[T], T]:
    """Declare a controller URL prefix and its documentation tags."""
    metadata = ControllerMetadata(_normalize_prefix(prefix), tuple(tags or ()))

    def decorate(controller_class: T) -> T:
        setattr(controller_class, "__aether_controller__", metadata)
        return controller_class

    return decorate


def _route(
    method: str,
    path: str,
    *,
    summary: str | None = None,
    operation_id: str | None = None,
    status_code: int = 200,
) -> Callable[[Handler], Handler]:
    route = RouteMetadata(
        method=method,
        path=_normalize_route(path),
        summary=summary,
        operation_id=operation_id,
        status_code=status_code,
    )

    def decorate(handler: Handler) -> Handler:
        override_code = getattr(handler, "__aether_http_code__", None)
        effective_route = (
            RouteMetadata(
                method=route.method,
                path=route.path,
                summary=route.summary,
                operation_id=route.operation_id,
                status_code=override_code,
                responses=route.responses,
            )
            if isinstance(override_code, int)
            else route
        )
        setattr(handler, "__aether_route__", effective_route)
        return handler

    return decorate


def Get(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
) -> Callable[[Handler], Handler]:
    """Register a GET endpoint on a controller method."""
    return _route("GET", path, summary=summary, operation_id=operation_id)


def Post(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
    status_code: int = 201,
) -> Callable[[Handler], Handler]:
    """Register a POST endpoint and its default success status."""
    return _route(
        "POST",
        path,
        summary=summary,
        operation_id=operation_id,
        status_code=status_code,
    )


def Put(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
) -> Callable[[Handler], Handler]:
    """Register a PUT endpoint on a controller method."""
    return _route("PUT", path, summary=summary, operation_id=operation_id)


def Patch(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
) -> Callable[[Handler], Handler]:
    """Register a PATCH endpoint on a controller method."""
    return _route("PATCH", path, summary=summary, operation_id=operation_id)


def Delete(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
    status_code: int = 204,
) -> Callable[[Handler], Handler]:
    """Register a DELETE endpoint and its default success status."""
    return _route(
        "DELETE",
        path,
        summary=summary,
        operation_id=operation_id,
        status_code=status_code,
    )


def ApiResponse(
    status_code: int,
    *,
    description: str = "Response",
    model: object | None = None,
) -> Callable[[Handler], Handler]:
    """Document an endpoint response for OpenAPI generation."""
    response = ResponseMetadata(status_code, description, model)

    def decorate(handler: Handler) -> Handler:
        existing = tuple(getattr(handler, "__aether_responses__", ()))
        setattr(handler, "__aether_responses__", (*existing, response))
        route = getattr(handler, "__aether_route__", None)
        if isinstance(route, RouteMetadata):
            setattr(
                handler,
                "__aether_route__",
                RouteMetadata(
                    method=route.method,
                    path=route.path,
                    summary=route.summary,
                    operation_id=route.operation_id,
                    status_code=route.status_code,
                    responses=(*route.responses, response),
                ),
            )
        return handler

    return decorate


def ApiBearerAuth(name: str = "BearerAuth") -> Callable[[T | Handler], T | Handler]:
    """Document bearer-token security for a controller or endpoint."""
    if not name:
        raise ValueError("Security scheme name must not be empty")

    def decorate(target: T | Handler) -> T | Handler:
        existing = tuple(getattr(target, "__aether_security__", ()))
        setattr(target, "__aether_security__", (*existing, name))
        return target

    return decorate


def UseGuards(*guards: type) -> Callable[[T | Handler], T | Handler]:
    """Apply guard classes to a controller or route method."""
    return _append_metadata("__aether_guards__", guards)


def UseInterceptors(*interceptors: type) -> Callable[[T | Handler], T | Handler]:
    """Apply interceptor classes to a controller or route method."""
    return _append_metadata("__aether_interceptors__", interceptors)


def UseFilters(*filters: type) -> Callable[[T | Handler], T | Handler]:
    """Apply exception filter classes to a controller or route method."""
    return _append_metadata("__aether_filters__", filters)


def Catch(*exception_types: type[BaseException]) -> Callable[[T], T]:
    """Declare which exception types an exception-filter class handles."""
    if not exception_types or any(
        not issubclass(exception_type, BaseException)
        for exception_type in exception_types
    ):
        raise TypeError("Catch requires one or more exception classes")

    def decorate(filter_class: T) -> T:
        setattr(filter_class, "__aether_catches__", tuple(exception_types))
        return filter_class

    return decorate


def Middleware() -> Callable[[T], T]:
    """Mark a class as an HTTP middleware provider for adapter registration."""
    def decorate(middleware_class: T) -> T:
        setattr(middleware_class, "__aether_middleware__", True)
        return middleware_class

    return decorate


def _append_metadata(
    attribute: str,
    values: Sequence[type],
) -> Callable[[T | Handler], T | Handler]:
    def decorate(target: T | Handler) -> T | Handler:
        existing = tuple(getattr(target, attribute, ()))
        setattr(target, attribute, (*existing, *values))
        return target

    return decorate


def HttpCode(status_code: int) -> Callable[[Handler], Handler]:
    """Override the default HTTP success status code on a controller method."""

    def decorate(handler: Handler) -> Handler:
        route = getattr(handler, "__aether_route__", None)
        if isinstance(route, RouteMetadata):
            setattr(
                handler,
                "__aether_route__",
                RouteMetadata(
                    method=route.method,
                    path=route.path,
                    summary=route.summary,
                    operation_id=route.operation_id,
                    status_code=status_code,
                    responses=route.responses,
                ),
            )
        else:
            setattr(handler, "__aether_http_code__", status_code)
        return handler

    return decorate


def _normalize_prefix(prefix: str) -> str:
    if not prefix or prefix == "/":
        return ""
    return "/" + prefix.strip("/")


def _normalize_route(path: str) -> str:
    if not path:
        return "/"
    return "/" + path.strip("/") if path != "/" else "/"


__all__ = [
    "ApiBearerAuth",
    "ApiResponse",
    "Catch",
    "Controller",
    "ControllerMetadata",
    "Delete",
    "Get",
    "HttpCode",
    "Middleware",
    "Patch",
    "Post",
    "Put",
    "ResponseMetadata",
    "RouteMetadata",
    "UseFilters",
    "UseGuards",
    "UseInterceptors",
]
