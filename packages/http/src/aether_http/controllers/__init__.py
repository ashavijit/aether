# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Controller declaration decorators and immutable route metadata."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T", bound=type)
HandlerT = TypeVar("HandlerT", bound=Callable[..., object])
Decorated = TypeVar("Decorated", bound=type | Callable[..., object])

_CONTROLLER_ATTR = "__aether_controller__"
_ROUTE_ATTR = "__aether_route__"
_RESPONSES_ATTR = "__aether_responses__"
_SECURITY_ATTR = "__aether_security__"
_CATCHES_ATTR = "__aether_catches__"
_MIDDLEWARE_ATTR = "__aether_middleware__"
_HTTP_CODE_ATTR = "__aether_http_code__"
_PIPES_ATTR = "__aether_pipes__"
_RESPONSE_HEADERS_ATTR = "__aether_response_headers__"
_VERSION_ATTR = "__aether_version__"
_TAGS_ATTR = "__aether_tags__"
_API_PARAMS_ATTR = "__aether_api_params__"
_API_EXCLUDE_ATTR = "__aether_api_exclude__"
_DEPRECATED_ATTR = "__aether_deprecated__"
_OAUTH2_SCHEMES_ATTR = "__aether_oauth2_schemes__"


@dataclass(frozen=True, slots=True)
class OAuth2SchemeMetadata:
    """OpenAPI 3.1 OAuth2 security scheme metadata attached to a route or controller."""

    scheme_name: str
    flows: dict[str, object]
    required_scopes: tuple[str, ...] = ()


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
    response_model: object | None = None


def Controller(
    prefix: str = "",
    *,
    tags: Sequence[str] | None = None,
) -> Callable[[T], T]:
    """Declare a controller URL prefix and its documentation tags.

    Args:
        prefix: Base URL path prepended to every route on the controller.
        tags: OpenAPI operation tags applied to all controller routes.

    Returns:
        Class decorator attaching ``ControllerMetadata``.
    """
    metadata = ControllerMetadata(_normalize_prefix(prefix), tuple(tags or ()))

    def decorate(controller_class: T) -> T:
        setattr(controller_class, _CONTROLLER_ATTR, metadata)
        return controller_class

    return decorate


def _route(
    method: str,
    path: str,
    *,
    summary: str | None = None,
    operation_id: str | None = None,
    status_code: int = 200,
    response_model: object | None = None,
) -> Callable[[HandlerT], HandlerT]:
    route = RouteMetadata(
        method=method,
        path=_normalize_route(path),
        summary=summary,
        operation_id=operation_id,
        status_code=status_code,
        response_model=response_model,
    )

    def decorate(handler: HandlerT) -> HandlerT:
        override_code = getattr(handler, _HTTP_CODE_ATTR, None)
        effective_route = (
            RouteMetadata(
                method=route.method,
                path=route.path,
                summary=route.summary,
                operation_id=route.operation_id,
                status_code=override_code,
                responses=route.responses,
                response_model=route.response_model,
            )
            if isinstance(override_code, int)
            else route
        )
        setattr(handler, _ROUTE_ATTR, effective_route)
        return handler

    return decorate


def Get(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
    response_model: object | None = None,
) -> Callable[[HandlerT], HandlerT]:
    """Register a GET endpoint on a controller method."""
    return _route(
        "GET",
        path,
        summary=summary,
        operation_id=operation_id,
        response_model=response_model,
    )


def Post(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
    status_code: int = 201,
    response_model: object | None = None,
) -> Callable[[HandlerT], HandlerT]:
    """Register a POST endpoint and its default success status."""
    return _route(
        "POST",
        path,
        summary=summary,
        operation_id=operation_id,
        status_code=status_code,
        response_model=response_model,
    )


def Put(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
    response_model: object | None = None,
) -> Callable[[HandlerT], HandlerT]:
    """Register a PUT endpoint on a controller method."""
    return _route(
        "PUT",
        path,
        summary=summary,
        operation_id=operation_id,
        response_model=response_model,
    )


def Patch(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
    response_model: object | None = None,
) -> Callable[[HandlerT], HandlerT]:
    """Register a PATCH endpoint on a controller method."""
    return _route(
        "PATCH",
        path,
        summary=summary,
        operation_id=operation_id,
        response_model=response_model,
    )


def Delete(
    path: str = "/",
    *,
    summary: str | None = None,
    operation_id: str | None = None,
    status_code: int = 204,
    response_model: object | None = None,
) -> Callable[[HandlerT], HandlerT]:
    """Register a DELETE endpoint and its default success status."""
    return _route(
        "DELETE",
        path,
        summary=summary,
        operation_id=operation_id,
        status_code=status_code,
        response_model=response_model,
    )


def ApiResponse(
    status_code: int,
    *,
    description: str = "Response",
    model: object | None = None,
) -> Callable[[HandlerT], HandlerT]:
    """Document an endpoint response for OpenAPI generation."""
    response = ResponseMetadata(status_code, description, model)

    def decorate(handler: HandlerT) -> HandlerT:
        existing = tuple(getattr(handler, _RESPONSES_ATTR, ()))
        setattr(handler, _RESPONSES_ATTR, (*existing, response))
        route = getattr(handler, _ROUTE_ATTR, None)
        if isinstance(route, RouteMetadata):
            setattr(
                handler,
                _ROUTE_ATTR,
                RouteMetadata(
                    method=route.method,
                    path=route.path,
                    summary=route.summary,
                    operation_id=route.operation_id,
                    status_code=route.status_code,
                    responses=(*route.responses, response),
                    response_model=route.response_model,
                ),
            )
        return handler

    return decorate


@dataclass(frozen=True, slots=True)
class ApiProperty:
    """Annotate a dataclass field with OpenAPI description, example, and deprecation."""

    description: str = ""
    example: object = None
    deprecated: bool = False


@dataclass(frozen=True, slots=True)
class ApiParameterDoc:
    """Documented extra query or header parameter for OpenAPI output."""

    name: str
    location: str
    description: str = ""
    required: bool = False
    schema_type: str = "string"


def ApiTags(*tags: str) -> Callable[[Decorated], Decorated]:
    """Attach OpenAPI tags to a controller class or route method."""
    cleaned = tuple(tag.strip() for tag in tags if tag.strip())
    if not cleaned:
        raise ValueError("ApiTags requires at least one non-empty tag")

    def decorate(target: Decorated) -> Decorated:
        existing = tuple(getattr(target, _TAGS_ATTR, ()))
        setattr(target, _TAGS_ATTR, (*existing, *cleaned))
        return target

    return decorate


def ApiQuery(
    name: str,
    *,
    description: str = "",
    required: bool = False,
    schema_type: str = "string",
) -> Callable[[HandlerT], HandlerT]:
    """Document a query parameter in OpenAPI for a route method."""
    doc = ApiParameterDoc(
        name=name,
        location="query",
        description=description,
        required=required,
        schema_type=schema_type,
    )

    def decorate(handler: HandlerT) -> HandlerT:
        existing = tuple(getattr(handler, _API_PARAMS_ATTR, ()))
        setattr(handler, _API_PARAMS_ATTR, (*existing, doc))
        return handler

    return decorate


def ApiHeader(
    name: str,
    *,
    description: str = "",
    required: bool = False,
    schema_type: str = "string",
) -> Callable[[HandlerT], HandlerT]:
    """Document an HTTP header parameter in OpenAPI for a route method."""
    doc = ApiParameterDoc(
        name=name,
        location="header",
        description=description,
        required=required,
        schema_type=schema_type,
    )

    def decorate(handler: HandlerT) -> HandlerT:
        existing = tuple(getattr(handler, _API_PARAMS_ATTR, ()))
        setattr(handler, _API_PARAMS_ATTR, (*existing, doc))
        return handler

    return decorate


def ApiExcludeEndpoint() -> Callable[[HandlerT], HandlerT]:
    """Exclude a route method from generated OpenAPI documentation."""

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _API_EXCLUDE_ATTR, True)
        return handler

    return decorate


def Deprecated(*, sunset: str | None = None) -> Callable[[HandlerT], HandlerT]:
    """Mark a route deprecated in OpenAPI and emit ``Deprecation`` response headers."""

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _DEPRECATED_ATTR, True)
        headers: list[tuple[bytes, bytes]] = [(b"deprecation", b"true")]
        if sunset is not None:
            headers.append((b"sunset", sunset.encode("latin-1")))
        existing = tuple(getattr(handler, _RESPONSE_HEADERS_ATTR, ()))
        setattr(handler, _RESPONSE_HEADERS_ATTR, (*existing, *headers))
        return handler

    return decorate


def ApiBearerAuth(name: str = "BearerAuth") -> Callable[[Decorated], Decorated]:
    """Document bearer-token security for a controller or endpoint."""
    if not name:
        raise ValueError("Security scheme name must not be empty")

    def decorate(target: Decorated) -> Decorated:
        existing = tuple(getattr(target, _SECURITY_ATTR, ()))
        setattr(target, _SECURITY_ATTR, (*existing, name))
        return target

    return decorate


def ApiOAuth2(
    scheme_name: str = "OAuth2PasswordBearer",
    *,
    token_url: str = "/auth/token",
    authorization_url: str | None = None,
    scopes: Mapping[str, str] | None = None,
    required_scopes: Sequence[str] = (),
) -> Callable[[Decorated], Decorated]:
    """Document an OpenAPI 3.1 OAuth2 flow on a controller or endpoint."""
    if not scheme_name:
        raise ValueError("OAuth2 scheme name must not be empty")
    flow_scopes = dict(scopes or {})
    flows: dict[str, object]
    if authorization_url is not None:
        flows = {
            "authorizationCode": {
                "authorizationUrl": authorization_url,
                "tokenUrl": token_url,
                "scopes": flow_scopes,
            }
        }
    else:
        flows = {
            "password": {
                "tokenUrl": token_url,
                "scopes": flow_scopes,
            }
        }
    meta = OAuth2SchemeMetadata(
        scheme_name=scheme_name,
        flows=flows,
        required_scopes=tuple(required_scopes),
    )

    def decorate(target: Decorated) -> Decorated:
        existing_sec = tuple(getattr(target, _SECURITY_ATTR, ()))
        if scheme_name not in existing_sec:
            setattr(target, _SECURITY_ATTR, (*existing_sec, scheme_name))
        existing_oauth = tuple(getattr(target, _OAUTH2_SCHEMES_ATTR, ()))
        setattr(target, _OAUTH2_SCHEMES_ATTR, (*existing_oauth, meta))
        return target

    return decorate


def UseGuards(*guards: type | object) -> Callable[[Decorated], Decorated]:
    """Apply guard classes or instances to a controller or route method."""
    return _append_metadata("__aether_guards__", guards)


def UseInterceptors(*interceptors: type | object) -> Callable[[Decorated], Decorated]:
    """Apply interceptor classes or instances to a controller or route method."""
    return _append_metadata("__aether_interceptors__", interceptors)


def UseFilters(*filters: type | object) -> Callable[[Decorated], Decorated]:
    """Apply exception filter classes or instances to a controller or route method."""
    return _append_metadata("__aether_filters__", filters)


def UsePipes(*pipes: object) -> Callable[[Decorated], Decorated]:
    """Apply validation or transformation pipes to a controller or route method.

    Args:
        pipes: Pipe classes (resolved via DI) or pipe instances.

    Returns:
        Decorator attaching pipe metadata.
    """

    def decorate(target: Decorated) -> Decorated:
        existing = tuple(getattr(target, _PIPES_ATTR, ()))
        setattr(target, _PIPES_ATTR, (*existing, *pipes))
        return target

    return decorate


def Catch(*exception_types: type[BaseException]) -> Callable[[T], T]:
    """Declare which exception types an exception-filter class handles."""
    if not exception_types or any(
        not issubclass(exception_type, BaseException)
        for exception_type in exception_types
    ):
        raise TypeError("Catch requires one or more exception classes")

    def decorate(filter_class: T) -> T:
        setattr(filter_class, _CATCHES_ATTR, tuple(exception_types))
        return filter_class

    return decorate


def Middleware() -> Callable[[T], T]:
    """Mark a class as an HTTP middleware provider for adapter registration."""

    def decorate(middleware_class: T) -> T:
        setattr(middleware_class, _MIDDLEWARE_ATTR, True)
        return middleware_class

    return decorate


def _append_metadata(
    attribute: str,
    values: Sequence[type | object],
) -> Callable[[Decorated], Decorated]:
    def decorate(target: Decorated) -> Decorated:
        existing = tuple(getattr(target, attribute, ()))
        setattr(target, attribute, (*existing, *values))
        return target

    return decorate


def HttpCode(status_code: int) -> Callable[[HandlerT], HandlerT]:
    """Override the default HTTP success status code on a controller method.

    Args:
        status_code: HTTP status code (for example ``200`` or ``202``).

    Returns:
        Method decorator updating route status metadata.
    """

    def decorate(handler: HandlerT) -> HandlerT:
        route = getattr(handler, _ROUTE_ATTR, None)
        if isinstance(route, RouteMetadata):
            setattr(
                handler,
                _ROUTE_ATTR,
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
            setattr(handler, _HTTP_CODE_ATTR, status_code)
        return handler

    return decorate


def ResponseHeader(name: str, value: str) -> Callable[[HandlerT], HandlerT]:
    """Attach a static HTTP response header to a controller method.

    Args:
        name: HTTP response header name.
        value: HTTP response header value.

    Returns:
        Method decorator recording the response header pair.
    """
    pair = (name.encode("latin-1"), value.encode("latin-1"))

    def decorate(handler: HandlerT) -> HandlerT:
        existing = tuple(getattr(handler, _RESPONSE_HEADERS_ATTR, ()))
        setattr(handler, _RESPONSE_HEADERS_ATTR, (*existing, pair))
        return handler

    return decorate


def Version(versions: str | Sequence[str]) -> Callable[[Decorated], Decorated]:
    """Declare one or more API versions on a controller class or route method.

    Args:
        versions: Version identifier (for example ``"1"``) or sequence of versions.

    Returns:
        Decorator attaching API version metadata.
    """
    normalized = (
        (versions,)
        if isinstance(versions, str)
        else tuple(str(item) for item in versions)
    )
    cleaned = tuple(item.strip().lstrip("v") for item in normalized if item.strip())
    if not cleaned:
        raise ValueError("Version requires at least one non-empty version string")

    def decorate(target: Decorated) -> Decorated:
        existing = tuple(getattr(target, _VERSION_ATTR, ()))
        setattr(target, _VERSION_ATTR, (*existing, *cleaned))
        return target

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
    "ApiExcludeEndpoint",
    "ApiHeader",
    "ApiParameterDoc",
    "ApiProperty",
    "ApiQuery",
    "ApiResponse",
    "ApiTags",
    "Catch",
    "Controller",
    "ControllerMetadata",
    "Delete",
    "Deprecated",
    "Get",
    "HttpCode",
    "Middleware",
    "Patch",
    "Post",
    "Put",
    "ResponseHeader",
    "ResponseMetadata",
    "RouteMetadata",
    "UseFilters",
    "UseGuards",
    "UseInterceptors",
    "UsePipes",
    "Version",
]
