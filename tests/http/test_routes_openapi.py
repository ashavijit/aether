# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import json
import unittest
from dataclasses import dataclass
from typing import Annotated

from aether import Application, Injectable, Module
from aether_http import (
    ApiBearerAuth,
    ASGIAdapter,
    Body,
    Catch,
    Controller,
    Get,
    Middleware,
    Param,
    Post,
    Query,
    Request,
    Response,
    UseFilters,
    UseGuards,
    UseInterceptors,
)


@dataclass(frozen=True, slots=True)
class CreateUser:
    """Request payload for creating a user."""

    name: str
    age: int


@Injectable()
class UserService:
    """Provide small in-memory user operations for HTTP tests."""

    async def get(self, user_id: int, active: bool) -> dict[str, object]:
        """Return a user representation for the requested identifier."""
        return {"id": user_id, "active": active}

    async def create(self, data: CreateUser) -> dict[str, object]:
        """Return the newly created user's data."""
        return {"name": data.name, "age": data.age}


@Controller("/users", tags=["users"])
class UsersController:
    """Expose user lookup and creation routes."""

    def __init__(self, users: UserService) -> None:
        """Create the controller with its user service."""
        self.users = users

    @Get("/{user_id}", summary="Get a user")
    async def get_user(
        self,
        user_id: Annotated[int, Param()],
        active: Annotated[bool, Query()] = False,
    ) -> dict[str, object]:
        """Return one user by identifier."""
        return await self.users.get(user_id, active)

    @Post("/", summary="Create a user")
    async def create_user(
        self,
        body: Annotated[CreateUser, Body()],
    ) -> dict[str, object]:
        """Create and return one user."""
        return await self.users.create(body)


class AllowGuard:
    """Allow this test route only when the configured API key is present."""

    async def can_activate(self, request: Request) -> bool:
        """Check the test API key header."""
        return request.headers.get("x-api-key") == "secret"


class WrappingInterceptor:
    """Wrap successful handler output in a response envelope."""

    async def intercept(self, request: object, next_handler: object) -> object:
        """Add a stable envelope around the downstream result."""
        result = await next_handler()  # type: ignore[operator]
        return {"data": result}


@Catch(LookupError)
class LookupFilter:
    """Convert lookup failures to a documented client response."""

    async def catch(self, error: Exception, request: object) -> Response:
        """Return a not-found response for lookup errors."""
        return Response(
            body=b'{"detail":"missing"}',
            status_code=404,
            headers=((b"content-type", b"application/json"),),
        )


@Middleware()
class HeaderMiddleware:
    """Add a response header after the downstream HTTP handler returns."""

    async def handle(self, request: object, next_handler: object) -> Response:
        """Call the next component and add a test response header."""
        response = await next_handler()  # type: ignore[operator]
        if not isinstance(response, Response):
            raise TypeError("Downstream middleware must return Response")
        return Response(
            body=response.body,
            status_code=response.status_code,
            headers=(*response.headers, (b"x-middleware", b"applied")),
        )


@ApiBearerAuth()
@Controller("/pipeline")
class PipelineController:
    """Exercise guards, interceptors, and exception filters."""

    @Get("/wrapped")
    @UseGuards(AllowGuard)
    @UseInterceptors(WrappingInterceptor)
    async def wrapped(self) -> dict[str, str]:
        """Return a value wrapped by an interceptor."""
        return {"message": "ok"}

    @Get("/missing")
    @UseFilters(LookupFilter)
    async def missing(self) -> dict[str, str]:
        """Raise an error mapped by an exception filter."""
        raise LookupError("missing")


@Module(
    controllers=[UsersController, PipelineController],
    providers=[
        UserService,
        AllowGuard,
        WrappingInterceptor,
        LookupFilter,
        HeaderMiddleware,
    ],
)
class UsersModule:
    """Compose the controller and service used by HTTP tests."""


class RoutedHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def _request(
        self,
        adapter: ASGIAdapter,
        *,
        path: str,
        method: str = "GET",
        query: bytes = b"",
        body: bytes = b"",
        headers: list[tuple[bytes, bytes]] | None = None,
    ) -> tuple[int, bytes, dict[bytes, bytes]]:
        messages = [{"type": "http.request", "body": body, "more_body": False}]
        sent: list[dict[str, object]] = []

        async def receive() -> dict[str, object]:
            return messages.pop(0)

        async def send(message: dict[str, object]) -> None:
            sent.append(message)

        scope: dict[str, object] = {
            "type": "http",
            "method": method,
            "path": path,
            "query_string": query,
            "headers": headers or [],
        }
        await adapter(scope, receive, send)
        response_start = sent[0]
        response_body = sent[1]
        status_val = response_start["status"]
        body_val = response_body["body"]
        headers_val = response_start["headers"]
        assert isinstance(status_val, int)
        assert isinstance(body_val, bytes)
        assert isinstance(headers_val, list)
        return status_val, body_val, dict(headers_val)

    async def test_controller_routes_bind_typed_parameters_and_json_body(self) -> None:
        adapter = ASGIAdapter(Application.create(UsersModule))
        status, body, _ = await self._request(
            adapter,
            path="/users/41",
            query=b"active=true",
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"id": 41, "active": True})

        adapter.use(HeaderMiddleware)
        status, _, response_headers = await self._request(
            adapter,
            path="/users/41",
            query=b"active=true",
        )
        self.assertEqual(status, 200)
        self.assertEqual(response_headers[b"x-middleware"], b"applied")

        status, body, _ = await self._request(
            adapter,
            path="/users",
            method="POST",
            body=b'{"name":"Ada","age":36}',
        )
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(body), {"name": "Ada", "age": 36})

        status, body, _ = await self._request(
            adapter,
            path="/users/not-an-integer",
        )
        self.assertEqual(status, 422)
        self.assertIn("user_id", json.loads(body)["detail"])

        status, body, _ = await self._request(
            adapter,
            path="/users",
            method="POST",
            body=b"not-json",
        )
        self.assertEqual(status, 400)
        self.assertIn("valid JSON", json.loads(body)["detail"])
        await adapter.application.close()

    async def test_guards_interceptors_and_filters_wrap_route_execution(self) -> None:
        adapter = ASGIAdapter(Application.create(UsersModule))
        status, body, _ = await self._request(adapter, path="/pipeline/wrapped")
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(body), {"detail": "Forbidden"})

        messages = [{"type": "http.request", "body": b"", "more_body": False}]
        sent: list[dict[str, object]] = []

        async def receive() -> dict[str, object]:
            return messages.pop(0)

        async def send(message: dict[str, object]) -> None:
            sent.append(message)

        await adapter(
            {
                "type": "http",
                "method": "GET",
                "path": "/pipeline/wrapped",
                "query_string": b"",
                "headers": [(b"x-api-key", b"secret")],
            },
            receive,
            send,
        )
        raw_body = sent[1]["body"]
        assert isinstance(raw_body, (bytes, bytearray, str))
        self.assertEqual(json.loads(raw_body), {"data": {"message": "ok"}})

        status, body, _ = await self._request(adapter, path="/pipeline/missing")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body), {"detail": "missing"})
        await adapter.application.close()

    async def test_openapi_and_swagger_redoc_pages_are_available(self) -> None:
        adapter = ASGIAdapter(Application.create(UsersModule))
        status, body, _ = await self._request(adapter, path="/openapi.json")
        document = json.loads(body)
        self.assertEqual(status, 200)
        self.assertEqual(document["openapi"], "3.1.0")
        operation = document["paths"]["/users/{user_id}"]["get"]
        self.assertEqual(operation["summary"], "Get a user")
        self.assertEqual(
            [parameter["in"] for parameter in operation["parameters"]],
            ["path", "query"],
        )
        create_operation = document["paths"]["/users"]["post"]
        self.assertEqual(
            create_operation["requestBody"]["content"]["application/json"]["schema"],
            {"$ref": "#/components/schemas/CreateUser"},
        )
        self.assertEqual(
            document["components"]["schemas"]["CreateUser"]["required"],
            ["name", "age"],
        )
        self.assertEqual(
            document["paths"]["/pipeline/wrapped"]["get"]["security"],
            [{"BearerAuth": []}],
        )
        self.assertEqual(
            document["components"]["securitySchemes"]["BearerAuth"],
            {"type": "http", "scheme": "bearer"},
        )

        status, body, headers = await self._request(adapter, path="/docs")
        self.assertEqual(status, 200)
        self.assertIn(b"SwaggerUIBundle", body)
        self.assertEqual(headers[b"content-type"], b"text/html; charset=utf-8")

        status, body, _ = await self._request(adapter, path="/redoc")
        self.assertEqual(status, 200)
        self.assertIn(b"<redoc", body)
        await adapter.application.close()
