# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import inspect
import logging
import types
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, is_dataclass
from enum import Enum
from typing import Literal, Protocol, Union, get_args, get_origin, get_type_hints

from aether_core import Application, ApplicationState
from aether_di import ProviderNotFoundError

from aether_http.context import ExecutionContext
from aether_http.exceptions import HTTPException, RequestValidationError
from aether_http.openapi import (
    OpenAPIConfig,
    OpenAPIGenerator,
    redoc_html,
    swagger_ui_html,
)
from aether_http.pipes import ArgumentMetadata, ValidationPipe
from aether_http.requests import Request
from aether_http.responses import (
    JSONResponse,
    Response,
    StreamingResponse,
    TextResponse,
)
from aether_http.routing import ParameterPlan, ParameterSource, Route, Router
from aether_http.websockets import (
    WebSocketRoute,
    WebSocketSession,
    collect_websocket_routes,
)

logger = logging.getLogger("aether.http")

type ASGIScope = dict[str, object]
type ASGIMessage = dict[str, object]
type ASGIReceive = Callable[[], Awaitable[ASGIMessage]]
type ASGISend = Callable[[ASGIMessage], Awaitable[None]]
type NextHandler = Callable[[], Awaitable[object]]


class ASGIApplication(Protocol):
    """Structural type for an ASGI 3.0 application callable."""

    async def __call__(
        self,
        scope: ASGIScope,
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        """Accept one ASGI connection scope and process its messages."""
        ...


class ASGIAdapter:
    """Serve Aether controllers and OpenAPI documentation as an ASGI app."""

    def __init__(
        self,
        application: Application,
        *,
        title: str | None = None,
        version: str | None = None,
        description: str = "",
        docs_url: str | None = "/docs",
        redoc_url: str | None = "/redoc",
        openapi_url: str | None = "/openapi.json",
        max_body_bytes: int = 10 * 1024 * 1024,
        global_prefix: str = "",
        version_prefix: str = "",
    ) -> None:
        """Wrap an application and configure API and interactive docs URLs."""
        if (docs_url or redoc_url) and not openapi_url:
            raise ValueError("Swagger/ReDoc pages require an OpenAPI JSON URL")
        self.application = application
        self.title = title or application.title or "Aether API"
        self.version = version or application.version or "0.1.0"
        self.description = description
        self.docs_url = _normalize_docs_path(docs_url)
        self.redoc_url = _normalize_docs_path(redoc_url)
        self.openapi_url = _normalize_docs_path(openapi_url)
        self.max_body_bytes = max_body_bytes
        self.global_prefix = _normalize_global_prefix(global_prefix)
        self.version_prefix = version_prefix.strip("/")
        self._openapi_config = OpenAPIConfig(
            title=self.title,
            version=self.version,
            description=description,
        )
        self._router: Router | None = None
        self._ws_routes: dict[str, WebSocketRoute] = {}
        self._openapi_document: dict[str, object] | None = None
        self._middlewares: list[type | object] = []
        self._startup_lock = asyncio.Lock()

    def use(self, middleware: type | object) -> ASGIAdapter:
        """Register HTTP middleware in request order and return this adapter."""
        self._middlewares.append(middleware)
        return self

    def set_global_prefix(self, prefix: str) -> ASGIAdapter:
        """Set a global URL prefix (for example ``'/api/v1'``) for all routes."""
        self.global_prefix = _normalize_global_prefix(prefix)
        return self

    def enable_versioning(self, prefix: str = "v") -> ASGIAdapter:
        """Enable URI-based API versioning (for example ``/v1/...``)."""
        cleaned = prefix.strip("/")
        if not cleaned:
            raise ValueError("Version prefix must not be empty")
        self.version_prefix = cleaned
        return self

    async def __call__(
        self,
        scope: ASGIScope,
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        """Dispatch an ASGI lifespan or HTTP scope."""
        scope_type = scope.get("type")
        if scope_type == "lifespan":
            await self._handle_lifespan(receive, send)
            return
        if scope_type == "http":
            await self._handle_http(scope, receive, send)
            return
        if scope_type == "websocket":
            await self._handle_websocket(scope, receive, send)
            return
        raise ValueError(f"Unsupported ASGI scope type: {scope_type!r}")

    async def _handle_lifespan(
        self,
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        while True:
            message = await receive()
            message_type = message.get("type")
            if message_type == "lifespan.startup":
                try:
                    await self._ensure_started()
                except Exception as error:
                    await send(
                        {
                            "type": "lifespan.startup.failed",
                            "message": str(error),
                        }
                    )
                    return
                await send({"type": "lifespan.startup.complete"})
            elif message_type == "lifespan.shutdown":
                try:
                    await self.application.close()
                except Exception as error:
                    await send(
                        {
                            "type": "lifespan.shutdown.failed",
                            "message": str(error),
                        }
                    )
                    return
                await send({"type": "lifespan.shutdown.complete"})
                return

    async def _handle_http(
        self,
        scope: ASGIScope,
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        try:
            await self._ensure_started()
            request = Request(
                scope=scope,
                body=await _read_body(receive, max_bytes=self.max_body_bytes),
            )
            async with self.application.container.request_context():
                response = await _dispatch_response(
                    self._dispatch_with_middleware, request
                )
        except HTTPException as error:
            response = JSONResponse(
                {"detail": error.detail}, status_code=error.status_code
            )
        except Exception:
            logger.exception("Unhandled exception while handling HTTP request")
            response = JSONResponse(
                {"detail": "Internal Server Error"}, status_code=500
            )
        method = str(scope.get("method", "GET")).upper()
        if isinstance(response, StreamingResponse):
            await _send_streaming_response(send, response, method=method)
        else:
            await _send_response(send, response, method=method)

    async def _ensure_started(self) -> None:
        async with self._startup_lock:
            if self._router is not None:
                return
            started_here = self.application.state is ApplicationState.NEW
            if started_here:
                await self.application.start()
            elif self.application.state is not ApplicationState.RUNNING:
                raise RuntimeError(
                    "ASGI adapter requires an unstarted or running application"
                )
            try:
                router = Router.from_application(
                    self.application,
                    prefix=self.global_prefix,
                    version_prefix=self.version_prefix,
                )
                reserved_paths = {
                    path
                    for path in (self.docs_url, self.redoc_url, self.openapi_url)
                    if path is not None
                }
                conflicts = sorted(
                    route.path
                    for route in router.routes
                    if route.path in reserved_paths
                )
                if conflicts:
                    raise ValueError(
                        f"Controller route conflicts with documentation path: "
                        f"{conflicts[0]}"
                    )
                generator = OpenAPIGenerator(router.routes, self._openapi_config)
                self._openapi_document = generator.document()
                self._ws_routes = collect_websocket_routes(
                    self.application.graph.modules,
                    lambda module_cls: (
                        self.application.graph.metadata_for(module_cls).controllers
                    ),
                )
                self._router = router
            except BaseException:
                if started_here:
                    await self.application.close()
                raise

    async def _dispatch_with_middleware(
        self, request: Request
    ) -> Response | StreamingResponse:
        async def dispatch(index: int) -> object:
            if index == len(self._middlewares):
                return await self._dispatch(request)
            middleware = self._middlewares[index]
            instance: object
            if isinstance(middleware, type):
                instance = await self.application.container.resolve(middleware)
            else:
                instance = middleware
            handle = getattr(instance, "handle", None)
            if not callable(handle):
                raise TypeError(
                    f"Middleware {type(instance).__qualname__} needs "
                    "handle(request, next)"
                )
            result = handle(request, lambda: dispatch(index + 1))
            return await _maybe_await(result)

        try:
            result = await dispatch(0)
        except Exception as error:
            return await self._handle_exception(error, request)
        if isinstance(result, StreamingResponse):
            return result
        return _to_response(result)

    async def _dispatch(self, request: Request) -> object:
        if request.path == self.openapi_url and self._openapi_document is not None:
            return JSONResponse(self._openapi_document)
        if request.path == self.docs_url and self.docs_url is not None:
            page = swagger_ui_html(self.openapi_url or "/openapi.json", self.title)
            return Response(
                body=page,
                headers=((b"content-type", b"text/html; charset=utf-8"),),
            )
        if request.path == self.redoc_url and self.redoc_url is not None:
            page = redoc_html(self.openapi_url or "/openapi.json", self.title)
            return Response(
                body=page,
                headers=((b"content-type", b"text/html; charset=utf-8"),),
            )
        if self._router is None:
            raise RuntimeError("HTTP router was not initialized")
        route, path_params = self._router.match(request.method, request.path)
        return await self._execute_route(route, path_params, request)

    async def _handle_websocket(
        self,
        scope: ASGIScope,
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        await self._ensure_started()
        path = str(scope.get("path", "/"))
        ws_route = self._ws_routes.get(path)
        if ws_route is None:
            await send({"type": "websocket.close", "code": 4404})
            return
        session = WebSocketSession(scope, receive, send)
        async with self.application.container.request_context():
            gateway: object = await self.application.container.resolve_in_module(
                ws_route.gateway, ws_route.module
            )
            if ws_route.connect_handler is not None:
                on_connect = getattr(gateway, ws_route.connect_handler)
                await _maybe_await(on_connect(session))
            if not session.accepted:
                await session.accept()
            while not session.closed:
                event = await session.receive()
                if event.get("type") == "websocket.disconnect":
                    session.closed = True
                    break
                text = event.get("text")
                if not isinstance(text, str):
                    continue
                try:
                    import json as json_lib

                    payload = json_lib.loads(text)
                except ValueError:
                    await session.send_json({"error": "Invalid JSON frame"})
                    continue
                if not isinstance(payload, dict):
                    continue
                event_name = payload.get("event")
                if isinstance(event_name, str) and event_name in ws_route.handlers:
                    handler_name = ws_route.handlers[event_name]
                    handler = getattr(gateway, handler_name)
                    reply = await _maybe_await(handler(session, payload.get("data")))
                    if reply is not None:
                        await session.send_json(reply)

    async def _execute_route(
        self,
        route: Route,
        path_params: dict[str, str],
        request: Request,
    ) -> Response | StreamingResponse:
        context = ExecutionContext(
            controller_class=route.controller,
            handler=route.handler_function,
            request=request,
        )
        try:
            for guard_type in route.guards:
                guard: object = await self.application.container.resolve_in_module(
                    guard_type, route.module
                )
                can_activate = getattr(guard, "can_activate", None)
                if not callable(can_activate):
                    raise TypeError(
                        f"Guard {guard_type.__qualname__} needs can_activate(request)"
                    )
                guard_arg: object = (
                    context if _expects_execution_context(can_activate) else request
                )
                allowed = await _maybe_await(can_activate(guard_arg))
                if not allowed:
                    raise HTTPException(403, "Forbidden")

            controller: object = await self.application.container.resolve_in_module(
                route.controller, route.module
            )
            handler = getattr(controller, route.handler_name)
            pipes: list[object] = []
            for pipe_entry in route.pipes:
                if isinstance(pipe_entry, type):
                    try:
                        pipes.append(
                            await self.application.container.resolve_in_module(
                                pipe_entry, route.module
                            )
                        )
                    except ProviderNotFoundError:
                        pipes.append(pipe_entry())
                else:
                    pipes.append(pipe_entry)

            async def invoke_handler() -> object:
                arguments = await _bind_parameters(
                    route.parameters, path_params, request, pipes=pipes
                )
                result = handler(**arguments)
                return await _maybe_await(result)

            next_handler: NextHandler = invoke_handler
            for interceptor_type in reversed(route.interceptors):
                interceptor: object = (
                    await self.application.container.resolve_in_module(
                        interceptor_type, route.module
                    )
                )
                intercept = getattr(interceptor, "intercept", None)
                if not callable(intercept):
                    raise TypeError(
                        f"Interceptor {interceptor_type.__qualname__} needs "
                        "intercept(request, next_handler)"
                    )
                previous_handler = next_handler
                intercept_arg: object = (
                    context if _expects_execution_context(intercept) else request
                )

                async def intercepted(
                    intercept_method: Callable[..., object] = intercept,
                    first_arg: object = intercept_arg,
                    next_method: NextHandler = previous_handler,
                ) -> object:
                    return await _maybe_await(intercept_method(first_arg, next_method))

                next_handler = intercepted

            result = await next_handler()
            if isinstance(result, StreamingResponse):
                if route.response_headers:
                    return StreamingResponse(
                        content=result.content,
                        status_code=result.status_code,
                        media_type=result.media_type,
                        headers=(*result.headers, *route.response_headers),
                    )
                return result
            response = _to_response(result, route.metadata.status_code)
            if route.response_headers:
                return Response(
                    body=response.body,
                    status_code=response.status_code,
                    headers=(*response.headers, *route.response_headers),
                )
            return response
        except Exception as error:
            return await self._handle_exception(error, request, route)

    async def _handle_exception(
        self,
        error: Exception,
        request: Request,
        route: Route | None = None,
    ) -> Response:
        if route is not None:
            for filter_type in route.filters:
                caught = tuple(getattr(filter_type, "__aether_catches__", ()))
                if caught and not isinstance(error, caught):
                    continue
                exception_filter: object = (
                    await self.application.container.resolve_in_module(
                        filter_type, route.module
                    )
                )
                catch = getattr(exception_filter, "catch", None)
                if not callable(catch):
                    raise TypeError(
                        f"Filter {filter_type.__qualname__} needs catch(error, request)"
                    )
                result = await _maybe_await(catch(error, request))
                return _to_response(result)
        if isinstance(error, HTTPException):
            return JSONResponse({"detail": error.detail}, status_code=error.status_code)
        logger.error(
            "Unhandled exception in route",
            exc_info=(type(error), error, error.__traceback__),
        )
        return JSONResponse({"detail": "Internal Server Error"}, status_code=500)


async def _bind_parameters(
    plans: tuple[ParameterPlan, ...],
    path_params: dict[str, str],
    request: Request,
    *,
    pipes: Sequence[object] = (),
) -> dict[str, object]:
    arguments: dict[str, object] = {}
    default_pipe = ValidationPipe()
    for plan in plans:
        if plan.source is ParameterSource.REQUEST:
            arguments[plan.name] = request
            continue
        if plan.source is ParameterSource.PATH:
            value: object = path_params.get(plan.source_name)
        elif plan.source is ParameterSource.QUERY:
            if _is_list_annotation(plan.annotation):
                raw_list = request.query_list.get(plan.source_name)
                value = raw_list if raw_list is not None else None
            else:
                value = request.query_params.get(plan.source_name)
        elif plan.source is ParameterSource.HEADER:
            value = request.headers.get(plan.source_name)
        elif plan.source is ParameterSource.COOKIE:
            value = request.cookies.get(plan.source_name)
        elif plan.source is ParameterSource.BODY:
            value = await request.json()
        elif plan.source is ParameterSource.FORM:
            form_data = await request.form()
            value = form_data.get(plan.source_name) if plan.source_name else form_data
        else:
            raise RuntimeError(f"Unsupported parameter source {plan.source!r}")

        source_kind: Literal["body", "query", "param", "header", "custom"] = (
            "param"
            if plan.source is ParameterSource.PATH
            else "query"
            if plan.source is ParameterSource.QUERY
            else "header"
            if plan.source is ParameterSource.HEADER
            else "body"
        )
        arg_meta = ArgumentMetadata(
            type=source_kind,
            metatype=plan.annotation,
            data=plan.source_name,
        )
        for pipe in pipes:
            transform = getattr(pipe, "transform", None)
            if callable(transform):
                value = await _maybe_await(transform(value, arg_meta))

        if value is None:
            if plan.required:
                raise RequestValidationError(
                    f"Missing required {plan.source.value} value {plan.source_name!r}"
                )
            arguments[plan.name] = plan.default
            continue
        arguments[plan.name] = default_pipe.transform(value, arg_meta)
    return arguments


def _is_list_annotation(annotation: object) -> bool:
    origin = get_origin(annotation)
    if origin is list:
        return True
    if origin in (Union, types.UnionType):
        return any(
            get_origin(arg) is list
            for arg in get_args(annotation)
            if arg is not type(None)
        )
    return False


def _expects_execution_context(callable_obj: Callable[..., object]) -> bool:
    try:
        hints = get_type_hints(callable_obj)
    except (AttributeError, NameError, TypeError):
        return False
    params = list(inspect.signature(callable_obj).parameters.values())
    if not params:
        return False
    return hints.get(params[0].name) is ExecutionContext


def _to_response(value: object, default_status: int = 200) -> Response:
    if isinstance(value, Response):
        return value
    if value is None:
        return Response(status_code=default_status)
    if isinstance(value, str):
        return TextResponse(value, status_code=default_status)
    if isinstance(value, bytes):
        return Response(
            body=value,
            status_code=default_status,
            headers=((b"content-type", b"application/octet-stream"),),
        )
    if is_dataclass(value) and not isinstance(value, type):
        value = asdict(value)
    if isinstance(value, Enum):
        value = value.value
    return JSONResponse(value, status_code=default_status)


def _normalize_global_prefix(prefix: str) -> str:
    stripped = prefix.strip("/")
    return f"/{stripped}" if stripped else ""


async def _read_body(
    receive: ASGIReceive, *, max_bytes: int = 10 * 1024 * 1024
) -> bytes:
    chunks = bytearray()
    while True:
        message = await receive()
        if message.get("type") == "http.disconnect":
            break
        if message.get("type") != "http.request":
            continue
        body = message.get("body", b"")
        if isinstance(body, bytes):
            if len(chunks) + len(body) > max_bytes:
                raise HTTPException(413, "Payload Too Large")
            chunks.extend(body)
        if not message.get("more_body", False):
            break
    return bytes(chunks)


async def _dispatch_response(
    dispatcher: Callable[[Request], Awaitable[Response | StreamingResponse]],
    request: Request,
) -> Response | StreamingResponse:
    return await dispatcher(request)


async def _send_streaming_response(
    send: ASGISend,
    response: StreamingResponse,
    *,
    method: str,
) -> None:
    headers = list(response.headers)
    if not any(name.lower() == b"content-type" for name, _ in headers):
        headers.append((b"content-type", response.media_type.encode("latin-1")))
    await send(
        {
            "type": "http.response.start",
            "status": response.status_code,
            "headers": headers,
        }
    )
    if method == "HEAD":
        await send({"type": "http.response.body", "body": b"", "more_body": False})
        return
    async for chunk in response.content:
        if chunk:
            await send({"type": "http.response.body", "body": chunk, "more_body": True})
    await send({"type": "http.response.body", "body": b"", "more_body": False})


async def _send_response(
    send: ASGISend,
    response: Response,
    *,
    method: str,
) -> None:
    headers = list(response.headers)
    no_content = response.status_code in {204, 304}
    if no_content:
        headers = [
            (name, value)
            for name, value in headers
            if name.lower() != b"content-length"
        ]
        body = b""
    else:
        body = response.body
    if not no_content and not any(
        name.lower() == b"content-length" for name, _ in headers
    ):
        headers.append((b"content-length", str(len(response.body)).encode("ascii")))
    await send(
        {
            "type": "http.response.start",
            "status": response.status_code,
            "headers": headers,
        }
    )
    await send(
        {
            "type": "http.response.body",
            "body": b"" if method == "HEAD" else body,
        }
    )


async def _maybe_await(value: object) -> object:
    if inspect.isawaitable(value):
        return await value
    return value


def _normalize_docs_path(path: str | None) -> str | None:
    if path is None:
        return None
    if not path.startswith("/"):
        raise ValueError("Documentation URLs must start with '/'")
    return path.rstrip("/") or "/"


__all__ = ["ASGIAdapter", "ASGIApplication"]
