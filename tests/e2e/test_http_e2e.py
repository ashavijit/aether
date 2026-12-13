# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import unittest
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from aether import Global, Injectable, Module, Scope
from aether_http import (
    Catch,
    Controller,
    Get,
    HttpCode,
    HTTPException,
    JSONResponse,
    Middleware,
    Request,
    Response,
    UseFilters,
    UseGuards,
    UseInterceptors,
)
from aether_testing import TestApplication, TestHttpClient

from examples.modular_api.app_module import AppModule
from examples.modular_api.main import create_app
from examples.modular_api.persistence.repositories.user_repository import UserRepository
from examples.modular_api.users.entities.user import User


class _StubUserRepository:
    async def list(self) -> list[User]:
        return [User(id=99, name="Override User", email="override@example.test")]

    async def get(self, user_id: int) -> User | None:
        if user_id == 99:
            return User(id=99, name="Override User", email="override@example.test")
        return None

    async def create(self, name: str, email: str) -> User:
        return User(id=100, name=name, email=email)

    async def update(self, user_id: int, name: str, email: str) -> User | None:
        return User(id=user_id, name=name, email=email)

    async def delete(self, user_id: int) -> bool:
        return user_id == 99


_PIPELINE_EVENTS: list[str] = []


@dataclass(frozen=True, slots=True)
class _TraceId:
    value: str


@Injectable(scope=Scope.REQUEST)
class _RequestTrace:
    counter = 0

    def __init__(self) -> None:
        _RequestTrace.counter += 1
        self.trace = _TraceId(f"req-{_RequestTrace.counter}")


@Injectable()
class _LifecycleTracker:
    async def on_module_init(self) -> None:
        _PIPELINE_EVENTS.append("init")

    async def on_module_destroy(self) -> None:
        _PIPELINE_EVENTS.append("destroy")


@Middleware()
class _MarkerMiddleware:
    async def handle(
        self,
        request: Request,
        next_handler: Callable[[], Awaitable[Response]],
    ) -> Response:
        _PIPELINE_EVENTS.append(f"mw:{request.path}")
        return await next_handler()


@Injectable()
class _HeaderGuard:
    async def can_activate(self, request: Request) -> bool:
        return request.headers.get("x-api-key") == "secret"


@Injectable()
class _EnvelopeInterceptor:
    async def intercept(
        self,
        request: Request,
        next_handler: Callable[[], Awaitable[object]],
    ) -> object:
        payload = await next_handler()
        return {"ok": True, "data": payload}


@Injectable()
@Catch(HTTPException)
class _CustomHttpFilter:
    async def catch(self, error: HTTPException, request: Request) -> Response:
        return JSONResponse(
            {"filtered": True, "detail": error.detail},
            status_code=error.status_code,
        )


@Global()
@Module(providers=[_RequestTrace], exports=[_RequestTrace])
class _GlobalTraceModule:
    pass


@Injectable(scope=Scope.REQUEST)
@Controller("/items")
@UseGuards(_HeaderGuard)
@UseInterceptors(_EnvelopeInterceptor)
@UseFilters(_CustomHttpFilter)
class _ItemsController:
    def __init__(self, trace: _RequestTrace) -> None:
        self._trace = trace

    @Get("/")
    @HttpCode(202)
    async def get_item(self) -> dict[str, str]:
        return {"trace": self._trace.trace.value}

    @Get("/boom")
    async def boom(self) -> dict[str, str]:
        raise HTTPException(418, "teapot")


@Module(
    imports=[_GlobalTraceModule],
    controllers=[_ItemsController],
    providers=[
        _LifecycleTracker,
        _HeaderGuard,
        _EnvelopeInterceptor,
        _CustomHttpFilter,
        _MarkerMiddleware,
    ],
)
class _PipelineModule:
    pass


class HttpE2ETests(unittest.IsolatedAsyncioTestCase):
    """End-to-end HTTP tests using ``TestApplication`` and ``TestHttpClient``."""

    async def test_modular_api_crud_and_docs_e2e(self) -> None:
        """Exercise full CRUD, HEAD, OpenAPI, Swagger, and ReDoc over TestHttpClient."""
        async with TestApplication(
            AppModule, title="E2E Users API", version="1.0.0"
        ) as test_app:
            client = test_app.create_http_client()

            created = await client.post(
                "/users",
                json={"name": "Grace", "email": "grace@example.test"},
            )
            self.assertEqual(created.status_code, 201)
            self.assertEqual(
                created.json(),
                {"id": 1, "name": "Grace", "email": "grace@example.test"},
            )

            listed = await client.get("/users")
            self.assertEqual(listed.status_code, 200)
            self.assertEqual(len(listed.json()), 1)  # type: ignore[arg-type]

            filtered = await client.get("/users", query={"search": "grace"})
            self.assertEqual(filtered.status_code, 200)
            self.assertEqual(len(filtered.json()), 1)  # type: ignore[arg-type]

            empty_search = await client.get("/users", query={"search": "nobody"})
            self.assertEqual(empty_search.status_code, 200)
            self.assertEqual(empty_search.json(), [])

            audit_denied = await client.get("/audit")
            self.assertEqual(audit_denied.status_code, 403)
            self.assertEqual(
                audit_denied.json(),
                {"statusCode": 403, "message": "Forbidden", "path": "/audit"},
            )

            audit_ok = await client.get(
                "/audit", headers={"x-admin-token": "secret-admin-token"}
            )
            self.assertEqual(audit_ok.status_code, 200)
            self.assertIn("handled:POST:/users", audit_ok.json()["events"])  # type: ignore[index]

            head_res = await client.head("/users")
            self.assertEqual(head_res.status_code, 200)
            self.assertEqual(head_res.body, b"")

            updated = await client.put(
                "/users/1",
                json={"name": "Grace Hopper", "email": "grace@example.test"},
            )
            self.assertEqual(updated.status_code, 200)
            self.assertEqual(updated.json()["name"], "Grace Hopper")  # type: ignore[index]

            patched = await client.patch(
                "/users/1",
                json={"name": "Rear Admiral Grace Hopper"},
            )
            self.assertEqual(patched.status_code, 200)
            self.assertEqual(
                patched.json(),
                {
                    "id": 1,
                    "name": "Rear Admiral Grace Hopper",
                    "email": "grace@example.test",
                },
            )

            deleted = await client.delete("/users/1")
            self.assertEqual(deleted.status_code, 204)
            self.assertEqual(deleted.body, b"")

            openapi = await client.get("/openapi.json")
            self.assertEqual(openapi.status_code, 200)
            self.assertEqual(openapi.json()["info"]["title"], "E2E Users API")  # type: ignore[index]

            swagger = await client.get("/docs")
            self.assertEqual(swagger.status_code, 200)
            self.assertIn("SwaggerUIBundle", swagger.text)

            redoc = await client.get("/redoc")
            self.assertEqual(redoc.status_code, 200)
            self.assertIn("<redoc", redoc.text)

    async def test_provider_override_affects_http_endpoints(self) -> None:
        """Verify DI provider overrides propagate cleanly into HTTP controllers."""
        test_app = TestApplication(AppModule, title="Overridden API")
        test_app.override_value(UserRepository, _StubUserRepository())

        async with test_app:
            client = test_app.create_http_client()
            response = await client.get("/users")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json(),
                [{"id": 99, "name": "Override User", "email": "override@example.test"}],
            )

    async def test_nest_pipeline_and_lifecycle_e2e(self) -> None:
        """Exercise guards, interceptors, filters, request scope, and lifecycle."""
        _PIPELINE_EVENTS.clear()
        _RequestTrace.counter = 0

        async with TestApplication(_PipelineModule) as test_app:
            self.assertEqual(_PIPELINE_EVENTS, ["init"])
            client = test_app.create_http_client()

            denied = await client.get("/items")
            self.assertEqual(denied.status_code, 403)
            self.assertEqual(denied.json()["filtered"], True)  # type: ignore[index]

            first = await client.get("/items", headers={"x-api-key": "secret"})
            self.assertEqual(first.status_code, 202)
            self.assertEqual(first.json(), {"ok": True, "data": {"trace": "req-1"}})

            second = await client.get("/items", headers={"x-api-key": "secret"})
            self.assertEqual(second.status_code, 202)
            self.assertEqual(second.json(), {"ok": True, "data": {"trace": "req-2"}})

            boom = await client.get("/items/boom", headers={"x-api-key": "secret"})
            self.assertEqual(boom.status_code, 418)
            self.assertEqual(boom.json(), {"filtered": True, "detail": "teapot"})

        self.assertEqual(_PIPELINE_EVENTS[-1], "destroy")

    async def test_modular_api_entrypoint_middleware_e2e(self) -> None:
        """Boot examples.modular_api.main:create_app and verify middleware."""
        asgi_app = create_app()
        async with TestHttpClient(asgi_app) as client:
            created = await client.post(
                "/users",
                json={"name": "Linus", "email": "linus@example.test"},
            )
            self.assertEqual(created.status_code, 201)
            audit = await client.get(
                "/audit", headers={"x-admin-token": "secret-admin-token"}
            )
            self.assertEqual(audit.status_code, 200)
            self.assertIn("POST /users", audit.json()["events"])  # type: ignore[index]

            health = await client.get("/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(
                health.json(),
                {"status": "ok", "details": {"users_api": {"status": "up"}}},
            )
            self.assertIn("x-request-id", health.headers)

            listed = await client.get("/users")
            self.assertEqual(listed.headers["x-aether-api"], "0.2.0")

            exported = await client.get("/users/export")
            self.assertEqual(exported.status_code, 200)
            self.assertIn(b'"Linus"', exported.body)

            streamed = await client.get("/users/stream")
            self.assertEqual(streamed.status_code, 200)
            self.assertIn("event: users.count", streamed.text)
