# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import http
import inspect
import json
import logging
import types
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass, is_dataclass
from enum import Enum
from typing import Literal, Protocol, Union, get_args, get_origin, get_type_hints
from urllib.parse import parse_qs

from aether_core import Application, ApplicationState
from aether_di import ProviderNotFoundError, Scope, Token
from aether_di.providers import provider_scope

from aether_http.background import BackgroundTasks
from aether_http.context import ExecutionContext
from aether_http.depends import resolve_dependency
from aether_http.exceptions import HTTPException, RequestValidationError
from aether_http.middleware import (
    MiddlewareConsumer,
    MiddlewareRegistration,
)
from aether_http.openapi import (
    OpenAPIConfig,
    OpenAPIGenerator,
    redoc_html,
    swagger_ui_html,
)
from aether_http.pipes import ArgumentMetadata, ValidationPipe, filter_response_model
from aether_http.requests import Request
from aether_http.responses import (
    JSONResponse,
    Response,
    StreamingResponse,
    TextResponse,
    encode_json_bytes,
)
from aether_http.routing import ParameterPlan, ParameterSource, Route, Router
from aether_http.websockets import (
    WebSocketRoomManager,
    WebSocketRoute,
    WebSocketSession,
    collect_websocket_routes,
)

logger = logging.getLogger("aether.http")

APP_GUARD = Token[object]("APP_GUARD")
APP_PIPE = Token[object]("APP_PIPE")
APP_INTERCEPTOR = Token[object]("APP_INTERCEPTOR")
APP_FILTER = Token[object]("APP_FILTER")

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


@dataclass(frozen=True, slots=True)
class CompiledSyncRoute:
    """Pre-resolved controller handler and request metadata for sync fast path."""

    method: str
    path: str
    route: Route
    handler: Callable[..., object]
    status_code: int
    json_headers: list[tuple[bytes, bytes]]
    is_zero_arg: bool
    needs_query: bool
    needs_headers: bool
    needs_body: bool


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
        problem_details: bool = False,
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
        self._compiled_sync_routes: list[CompiledSyncRoute] = []
        self.global_prefix = _normalize_global_prefix(global_prefix)
        self.version_prefix = version_prefix.strip("/")
        self.problem_details = problem_details
        self._openapi_config = OpenAPIConfig(
            title=self.title,
            version=self.version,
            description=description,
        )
        self._router: Router | None = None
        self._ws_routes: dict[str, WebSocketRoute] = {}
        self._ws_room_managers: dict[str, WebSocketRoomManager] = {}
        self._openapi_document: dict[str, object] | None = None
        self._middlewares: list[type | object] = []
        self._scoped_middlewares: list[MiddlewareRegistration] = []
        self._global_guards: list[type | object] = []
        self._global_pipes: list[type | object] = []
        self._global_interceptors: list[type | object] = []
        self._global_filters: list[type | object] = []
        self._has_request_scoped = True
        self._startup_lock = asyncio.Lock()

    def use(self, middleware: type | object) -> ASGIAdapter:
        """Register HTTP middleware in request order and return this adapter."""
        self._middlewares.append(middleware)
        return self

    def enable_problem_details(self) -> ASGIAdapter:
        """Format ``HTTPException`` as RFC 9457 ``application/problem+json``."""
        self.problem_details = True
        return self

    def use_global_guards(self, *guards: type | object) -> ASGIAdapter:
        """Register one or more guards applied to every HTTP route."""
        self._global_guards.extend(guards)
        return self

    def use_global_pipes(self, *pipes: type | object) -> ASGIAdapter:
        """Register one or more pipes applied to every HTTP route parameter."""
        self._global_pipes.extend(pipes)
        return self

    def use_global_interceptors(self, *interceptors: type | object) -> ASGIAdapter:
        """Register one or more interceptors applied to every HTTP route."""
        self._global_interceptors.extend(interceptors)
        return self

    def use_global_filters(self, *filters: type | object) -> ASGIAdapter:
        """Register one or more exception filters applied to every HTTP route."""
        self._global_filters.extend(filters)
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

    async def handle_direct(
        self,
        method: str,
        path: str,
        *,
        query_string: bytes = b"",
        headers: tuple[tuple[bytes, bytes], ...] = (),
        body: bytes = b"",
    ) -> Response | StreamingResponse:
        """Dispatch an HTTP request directly without ASGI scope/closure overhead."""
        if self._router is None:
            await self._ensure_started()
        request = Request(
            scope={
                "method": method,
                "path": path,
                "query_string": query_string,
                "headers": headers,
            },
            body=body,
        )
        if self._has_request_scoped:
            async with self.application.container.request_context():
                resp = await _dispatch_response(self._dispatch_with_middleware, request)
        else:
            resp = await _dispatch_response(self._dispatch_with_middleware, request)
        if request is not None:
            bg = request.state.get("_aether_background_tasks")
            if isinstance(bg, BackgroundTasks):
                if isinstance(resp, StreamingResponse):
                    return _wrap_stream_with_cleanup(resp, bg.run_all)
                await bg.run_all()
        return resp

    @property
    def supports_sync_fast_path(self) -> bool:
        """Return ``True`` when all routes can execute synchronously without asyncio."""
        if self._router is None or self._has_request_scoped:
            return False
        if self._middlewares or self._scoped_middlewares:
            return False
        if (
            self._global_guards
            or self._global_interceptors
            or self._global_filters
            or self._global_pipes
        ):
            return False
        return all(
            not route.is_coroutine
            and not route.guards
            and not route.interceptors
            and not route.filters
            and not route.pipes
            and route.metadata.response_model is None
            and not any(
                p.source in {ParameterSource.DEPENDS, ParameterSource.BACKGROUND_TASKS}
                for p in route.parameters
            )
            for route in self._router.routes
        )

    def handle_sync(
        self,
        method: str,
        path: str,
        *,
        query_string: bytes = b"",
        headers: tuple[tuple[bytes, bytes], ...] = (),
        body: bytes = b"",
    ) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
        """Synchronously dispatch a route without any ``asyncio`` event loop."""
        router = self._router
        if router is None:
            raise RuntimeError("Router not initialized; call _ensure_started() first")
        try:
            route, path_params = router.match(method, path)
            controller: object = self.application.container.resolve_in_module_sync(
                route.controller, route.module
            )
            handler = getattr(controller, route.handler_name)
            arguments = _bind_parameters_sync(
                route.parameters,
                path_params,
                query_string,
                headers,
                body,
            )
            result = handler(**arguments)
            response = _to_response(result, route.metadata.status_code)
            resp_headers = list(response.headers)
            if route.response_headers:
                resp_headers.extend(route.response_headers)
            return (
                response.status_code,
                resp_headers,
                b"" if method == "HEAD" else response.body,
            )
        except HTTPException as error:
            err_resp = self._format_http_exception(error, path)
            return err_resp.status_code, list(err_resp.headers), err_resp.body
        except Exception:
            logger.exception("Unhandled exception in sync route")
            err_resp = JSONResponse(
                {"detail": "Internal Server Error"}, status_code=500
            )
            return err_resp.status_code, list(err_resp.headers), err_resp.body

    def compile_sync_routes(self) -> list[CompiledSyncRoute]:
        """Pre-resolve singleton controllers and parameter flags for ``start_sync``."""
        router = self._router
        if router is None:
            raise RuntimeError("Router not initialized; call _ensure_started() first")
        compiled: list[CompiledSyncRoute] = []
        for route in router.routes:
            controller: object = self.application.container.resolve_in_module_sync(
                route.controller, route.module
            )
            bound_handler: Callable[..., object] = getattr(
                controller, route.handler_name
            )
            params = route.parameters
            json_headers: list[tuple[bytes, bytes]] = [
                (b"content-type", b"application/json; charset=utf-8"),
                *route.response_headers,
            ]
            compiled.append(
                CompiledSyncRoute(
                    method=route.method,
                    path=route.path,
                    route=route,
                    handler=bound_handler,
                    status_code=route.metadata.status_code,
                    json_headers=json_headers,
                    is_zero_arg=len(params) == 0,
                    needs_query=any(p.source is ParameterSource.QUERY for p in params),
                    needs_headers=any(
                        p.source is ParameterSource.HEADER for p in params
                    ),
                    needs_body=any(p.source is ParameterSource.BODY for p in params),
                )
            )
        self._compiled_sync_routes = compiled
        return compiled

    def handle_sync_fast(
        self,
        route_id: int | None,
        method: str,
        path: str,
        path_params: dict[str, str] | None,
        query: bytes | None,
        headers: list[tuple[bytes, bytes]] | None,
        body: bytes | None,
    ) -> tuple[int, list[tuple[bytes, bytes]], bytes]:
        """Execute a pre-compiled sync route matched by Rust ``matchit``."""
        if route_id is None:
            return self.handle_sync(
                method,
                path,
                query_string=query or b"",
                headers=tuple(headers) if headers else (),
                body=body or b"",
            )
        compiled = self._compiled_sync_routes[route_id]
        try:
            if compiled.is_zero_arg:
                result = compiled.handler()
            else:
                arguments = _bind_parameters_sync(
                    compiled.route.parameters,
                    path_params or {},
                    query or b"",
                    tuple(headers) if headers else (),
                    body or b"",
                )
                result = compiled.handler(**arguments)
            if isinstance(result, Response):
                resp_headers = (
                    list(result.headers)
                    if not compiled.route.response_headers
                    else [*result.headers, *compiled.route.response_headers]
                )
                return (
                    result.status_code,
                    resp_headers,
                    b"" if method == "HEAD" else result.body,
                )
            if result is None:
                status = 204 if compiled.status_code == 200 else compiled.status_code
                return status, list(compiled.route.response_headers), b""
            payload = (
                b"" if method == "HEAD" else encode_json_bytes(result, compact=True)
            )
            return compiled.status_code, compiled.json_headers, payload
        except HTTPException as error:
            err_resp = self._format_http_exception(error, compiled.path)
            return err_resp.status_code, list(err_resp.headers), err_resp.body
        except Exception:
            logger.exception("Unhandled exception in compiled sync route")
            err_resp = JSONResponse(
                {"detail": "Internal Server Error"}, status_code=500
            )
            return err_resp.status_code, list(err_resp.headers), err_resp.body

    async def _handle_http(
        self,
        scope: ASGIScope,
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        request: Request | None = None
        try:
            if self._router is None:
                await self._ensure_started()
            request = Request(
                scope=scope,
                body=await _read_body(receive, max_bytes=self.max_body_bytes),
            )
            if self._has_request_scoped:
                async with self.application.container.request_context():
                    response = await _dispatch_response(
                        self._dispatch_with_middleware, request
                    )
            else:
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
        if request is not None:
            bg = request.state.get("_aether_background_tasks")
            if isinstance(bg, BackgroundTasks):
                await bg.run_all()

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
                await self._collect_app_enhancers()
                self._collect_module_middlewares()
                self._has_request_scoped = any(
                    provider_scope(binding.provider) is Scope.REQUEST
                    for binding in self.application.container.graph.bindings_in_order()
                )
                self._router = router
            except BaseException:
                if started_here:
                    await self.application.close()
                raise

    async def _collect_app_enhancers(self) -> None:
        token_targets: tuple[tuple[Token[object], list[type | object]], ...] = (
            (APP_GUARD, self._global_guards),
            (APP_PIPE, self._global_pipes),
            (APP_INTERCEPTOR, self._global_interceptors),
            (APP_FILTER, self._global_filters),
        )
        for token, target in token_targets:
            try:
                resolved: object = await self.application.container.resolve(token)
            except ProviderNotFoundError:
                continue
            target.append(resolved)

    def _collect_module_middlewares(self) -> None:
        consumer = MiddlewareConsumer()
        for module_cls in self.application.graph.modules:
            configure = getattr(module_cls, "configure", None)
            if callable(configure):
                instance = module_cls()
                instance.configure(consumer)
        self._scoped_middlewares = list(consumer.registrations)

    def _active_middlewares_for(self, request: Request) -> list[type | object]:
        if not self._scoped_middlewares:
            return self._middlewares
        active: list[type | object] = list(self._middlewares)
        for registration in self._scoped_middlewares:
            included = any(
                spec.matches(request.path, request.method)
                for spec in registration.includes
            )
            if not included:
                continue
            excluded = any(
                spec.matches(request.path, request.method)
                for spec in registration.excludes
            )
            if not excluded:
                active.extend(registration.middlewares)
        return active

    async def _dispatch_with_middleware(
        self, request: Request
    ) -> Response | StreamingResponse:
        if not self._middlewares and not self._scoped_middlewares:
            try:
                result = await self._dispatch(request)
            except Exception as error:
                return await self._handle_exception(error, request)
            if isinstance(result, StreamingResponse):
                return result
            return _to_response(result)

        middlewares = self._active_middlewares_for(request)

        async def dispatch(index: int) -> object:
            if index == len(middlewares):
                return await self._dispatch(request)
            middleware = middlewares[index]
            instance: object
            if isinstance(middleware, type):
                try:
                    instance = await self.application.container.resolve(middleware)
                except ProviderNotFoundError:
                    instance = middleware()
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
        room_manager = self._ws_room_managers.setdefault(
            ws_route.path, WebSocketRoomManager()
        )
        session = WebSocketSession(scope, receive, send, room_manager=room_manager)
        try:
            async with self.application.container.request_context():
                gateway: object = await self.application.container.resolve_in_module(
                    ws_route.gateway, ws_route.module
                )
                if ws_route.connect_handler is not None:
                    on_connect = getattr(gateway, ws_route.connect_handler)
                    await _maybe_await(on_connect(session))
                if not session.accepted:
                    await session.accept()
                gateway_guards = tuple(
                    getattr(ws_route.gateway, "__aether_guards__", ())
                )
                gateway_pipes = tuple(getattr(ws_route.gateway, "__aether_pipes__", ()))
                while not session.closed:
                    event = await session.receive()
                    if event.get("type") == "websocket.disconnect":
                        session.closed = True
                        break
                    text = event.get("text")
                    if not isinstance(text, str):
                        continue
                    try:
                        payload = json.loads(text)
                    except ValueError:
                        await session.send_json({"error": "Invalid JSON frame"})
                        continue
                    if not isinstance(payload, dict):
                        continue
                    event_name = payload.get("event")
                    if isinstance(event_name, str) and event_name in ws_route.handlers:
                        handler_name = ws_route.handlers[event_name]
                        handler_fn = getattr(ws_route.gateway, handler_name)
                        handler = getattr(gateway, handler_name)
                        guards = (
                            *gateway_guards,
                            *tuple(getattr(handler_fn, "__aether_guards__", ())),
                        )
                        allowed = True
                        for guard_entry in guards:
                            guard = await self._resolve_enhancer(
                                guard_entry, ws_route.module
                            )
                            can_activate = getattr(guard, "can_activate", None)
                            if callable(can_activate):
                                if not await _maybe_await(can_activate(session)):
                                    allowed = False
                                    break
                        if not allowed:
                            await session.send_json({"error": "Forbidden"})
                            continue
                        data_value: object = payload.get("data")
                        pipes = (
                            *gateway_pipes,
                            *tuple(getattr(handler_fn, "__aether_pipes__", ())),
                        )
                        arg_meta = ArgumentMetadata(
                            type="body", metatype=object, data=event_name
                        )
                        for pipe_entry in pipes:
                            pipe = await self._resolve_enhancer(
                                pipe_entry, ws_route.module
                            )
                            transform = getattr(pipe, "transform", None)
                            if callable(transform):
                                data_value = await _maybe_await(
                                    transform(data_value, arg_meta)
                                )
                        reply = await _maybe_await(handler(session, data_value))
                        if reply is not None:
                            await session.send_json(reply)
        finally:
            room_manager.leave_all(session)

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
            for guard_entry in (*self._global_guards, *route.guards):
                guard = await self._resolve_enhancer(guard_entry, route.module)
                can_activate = getattr(guard, "can_activate", None)
                if not callable(can_activate):
                    raise TypeError(
                        f"Guard {type(guard).__qualname__} needs can_activate(request)"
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
            pipes: list[object] = [
                await self._resolve_enhancer(pipe_entry, route.module)
                for pipe_entry in (*self._global_pipes, *route.pipes)
            ]

            async def invoke_handler() -> object:
                arguments = await _bind_parameters(
                    route.parameters,
                    path_params,
                    request,
                    pipes=pipes,
                    context=context,
                    dep_stack=dep_stack,
                    dep_cache=dep_cache,
                    container_resolver=lambda token: (
                        self.application.container.resolve_in_module(
                            token, route.module
                        )
                    ),
                )
                result = handler(**arguments)
                return await _maybe_await(result)

            next_handler: NextHandler = invoke_handler
            for interceptor_entry in reversed(
                (*self._global_interceptors, *route.interceptors)
            ):
                interceptor = await self._resolve_enhancer(
                    interceptor_entry, route.module
                )
                intercept = getattr(interceptor, "intercept", None)
                if not callable(intercept):
                    raise TypeError(
                        f"Interceptor {type(interceptor).__qualname__} needs "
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

            has_depends = any(
                p.source is ParameterSource.DEPENDS for p in route.parameters
            )
            dep_cache: dict[Callable[..., object], object] = {}
            dep_stack: AsyncExitStack | None = AsyncExitStack() if has_depends else None
            try:
                result = await next_handler()

                if route.metadata.response_model is not None and not isinstance(
                    result, (Response, StreamingResponse)
                ):
                    result = filter_response_model(
                        result, route.metadata.response_model
                    )

                if isinstance(result, StreamingResponse):
                    if dep_stack is not None:
                        owned_stack = dep_stack
                        dep_stack = None
                        return _wrap_stream_with_cleanup(
                            result, owned_stack.aclose, route.response_headers
                        )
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
            finally:
                if dep_stack is not None:
                    await dep_stack.aclose()
        except Exception as error:
            return await self._handle_exception(error, request, route)

    async def _resolve_enhancer(self, entry: type | object, module: type) -> object:
        if isinstance(entry, type):
            try:
                return await self.application.container.resolve_in_module(entry, module)
            except ProviderNotFoundError:
                return entry()
        return entry

    async def _handle_exception(
        self,
        error: Exception,
        request: Request,
        route: Route | None = None,
    ) -> Response:
        filter_entries: list[type | object] = []
        if route is not None:
            filter_entries.extend(route.filters)
        filter_entries.extend(self._global_filters)
        for filter_entry in filter_entries:
            filter_type = (
                filter_entry if isinstance(filter_entry, type) else type(filter_entry)
            )
            caught = tuple(getattr(filter_type, "__aether_catches__", ()))
            if caught and not isinstance(error, caught):
                continue
            if route is not None:
                exception_filter = await self._resolve_enhancer(
                    filter_entry, route.module
                )
            elif isinstance(filter_entry, type):
                try:
                    exception_filter = await self.application.container.resolve(
                        filter_entry
                    )
                except ProviderNotFoundError:
                    exception_filter = filter_entry()
            else:
                exception_filter = filter_entry
            catch = getattr(exception_filter, "catch", None)
            if not callable(catch):
                raise TypeError(
                    f"Filter {filter_type.__qualname__} needs catch(error, request)"
                )
            result = await _maybe_await(catch(error, request))
            return _to_response(result)
        if isinstance(error, HTTPException):
            return self._format_http_exception(error, request.path)
        logger.error(
            "Unhandled exception in route",
            exc_info=(type(error), error, error.__traceback__),
        )
        return JSONResponse({"detail": "Internal Server Error"}, status_code=500)

    def _format_http_exception(
        self, error: HTTPException, instance_path: str
    ) -> Response:
        validation_errors = (
            list(error.errors)
            if isinstance(error, RequestValidationError) and error.errors
            else None
        )
        if not self.problem_details:
            body_data: dict[str, object] = {"detail": error.detail}
            if validation_errors is not None:
                body_data["errors"] = validation_errors
            return JSONResponse(body_data, status_code=error.status_code)
        try:
            title = http.HTTPStatus(error.status_code).phrase
        except ValueError:
            title = "HTTP Error"
        payload: dict[str, object] = {
            "type": "about:blank",
            "title": title,
            "status": error.status_code,
            "detail": error.detail,
            "instance": instance_path,
        }
        if validation_errors is not None:
            payload["errors"] = validation_errors
        return Response(
            body=json.dumps(payload).encode("utf-8"),
            status_code=error.status_code,
            headers=((b"content-type", b"application/problem+json; charset=utf-8"),),
        )


_DEFAULT_VALIDATION_PIPE = ValidationPipe()


def _bind_parameters_sync(
    plans: tuple[ParameterPlan, ...],
    path_params: dict[str, str],
    query_string: bytes,
    headers: tuple[tuple[bytes, bytes], ...],
    body: bytes,
) -> dict[str, object]:
    if not plans:
        return {}
    arguments: dict[str, object] = {}
    parsed_query: dict[str, list[str]] | None = None
    decoded_headers: dict[str, str] | None = None
    parsed_json: object = None
    json_loaded = False

    for plan in plans:
        if plan.source is ParameterSource.PATH:
            value: object = path_params.get(plan.source_name)
        elif plan.source is ParameterSource.QUERY:
            if parsed_query is None:
                parsed_query = (
                    parse_qs(query_string.decode("latin-1"), keep_blank_values=True)
                    if query_string
                    else {}
                )
            raw_list = parsed_query.get(plan.source_name)
            if _is_list_annotation(plan.annotation):
                value = raw_list
            else:
                value = raw_list[-1] if raw_list else None
        elif plan.source is ParameterSource.HEADER:
            if decoded_headers is None:
                decoded_headers = {
                    k.decode("latin-1").lower(): v.decode("latin-1") for k, v in headers
                }
            value = decoded_headers.get(plan.source_name)
        elif plan.source is ParameterSource.BODY:
            if not json_loaded:
                try:
                    parsed_json = json.loads(body)
                except (json.JSONDecodeError, UnicodeDecodeError) as error:
                    raise HTTPException(
                        400, "Request body must contain valid JSON"
                    ) from error
                json_loaded = True
            value = parsed_json
        else:
            raise HTTPException(
                500, f"Sync fast path does not support {plan.source.value!r}"
            )

        if value is None:
            if plan.required:
                raise RequestValidationError(
                    f"Missing required {plan.source.value} value {plan.source_name!r}"
                )
            arguments[plan.name] = plan.default
            continue

        arg_meta = ArgumentMetadata(
            type="body" if plan.source is ParameterSource.BODY else "query",
            metatype=plan.annotation,
            data=plan.source_name,
        )
        arguments[plan.name] = _DEFAULT_VALIDATION_PIPE.transform(value, arg_meta)
    return arguments


async def _bind_parameters(
    plans: tuple[ParameterPlan, ...],
    path_params: dict[str, str],
    request: Request,
    *,
    pipes: Sequence[object] = (),
    context: ExecutionContext | None = None,
    dep_stack: AsyncExitStack | None = None,
    dep_cache: dict[Callable[..., object], object] | None = None,
    container_resolver: Callable[[object], Awaitable[object]] | None = None,
) -> dict[str, object]:
    arguments: dict[str, object] = {}
    default_pipe = _DEFAULT_VALIDATION_PIPE
    for plan in plans:
        if plan.source is ParameterSource.REQUEST:
            arguments[plan.name] = request
            continue
        if plan.source is ParameterSource.BACKGROUND_TASKS:
            bg = request.state.get("_aether_background_tasks")
            if not isinstance(bg, BackgroundTasks):
                bg = BackgroundTasks()
                request.state["_aether_background_tasks"] = bg
            arguments[plan.name] = bg
            continue
        if plan.source is ParameterSource.DEPENDS and plan.depends_marker is not None:
            active_stack = dep_stack if dep_stack is not None else AsyncExitStack()
            active_cache = dep_cache if dep_cache is not None else {}
            arguments[plan.name] = await resolve_dependency(
                plan.depends_marker,
                request=request,
                path_params=path_params,
                stack=active_stack,
                cache=active_cache,
                container_resolver=container_resolver,
            )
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
        elif plan.source is ParameterSource.FILE:
            _, uploaded_files = await request.multipart()
            if plan.source_name:
                matched_files = uploaded_files.get(plan.source_name, [])
            else:
                matched_files = [
                    item for items in uploaded_files.values() for item in items
                ]
            if _is_list_annotation(plan.annotation):
                value = matched_files
            else:
                value = matched_files[0] if matched_files else None
        elif plan.source is ParameterSource.CUSTOM and plan.custom_marker is not None:
            active_context = context or ExecutionContext(
                controller_class=object,
                handler=lambda: None,
                request=request,
            )
            value = await _maybe_await(
                plan.custom_marker.factory(plan.custom_marker.data, active_context)
            )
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


def _wrap_stream_with_cleanup(
    stream: StreamingResponse,
    cleanup: Callable[[], Awaitable[None]],
    extra_headers: tuple[tuple[bytes, bytes], ...] = (),
) -> StreamingResponse:
    async def _guarded() -> AsyncIterator[bytes]:
        try:
            async for chunk in stream.content:
                yield chunk
        finally:
            await cleanup()

    return StreamingResponse(
        content=_guarded(),
        status_code=stream.status_code,
        media_type=stream.media_type,
        headers=(*stream.headers, *extra_headers),
    )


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
