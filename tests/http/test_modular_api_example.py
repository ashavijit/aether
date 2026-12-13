# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import json
import unittest

from aether_http import ASGIAdapter

from examples.modular_api.main import create_app


class ModularAPIExampleTests(unittest.IsolatedAsyncioTestCase):
    """Verify the documented CRUD example through its public ASGI boundary."""

    async def asyncSetUp(self) -> None:
        """Reset the example's process-local user store for each test."""
        self.app: ASGIAdapter = create_app()

    async def asyncTearDown(self) -> None:
        """Close the application container created for this test."""
        await self.app.application.close()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        body: bytes = b"",
    ) -> tuple[int, bytes, dict[bytes, bytes]]:
        """Send one ASGI request and return status, body, and response headers."""
        incoming = [{"type": "http.request", "body": body, "more_body": False}]
        outgoing: list[dict[str, object]] = []

        async def receive() -> dict[str, object]:
            return incoming.pop(0)

        async def send(message: dict[str, object]) -> None:
            outgoing.append(message)

        await self.app(
            {
                "type": "http",
                "method": method,
                "path": path,
                "query_string": b"",
                "headers": [],
            },
            receive,
            send,
        )
        start, content = outgoing
        status_val = start["status"]
        body_val = content["body"]
        headers_val = start["headers"]
        assert isinstance(status_val, int)
        assert isinstance(body_val, bytes)
        assert isinstance(headers_val, list)
        return status_val, body_val, dict(headers_val)

    async def test_crud_routes_create_read_replace_delete_users(self) -> None:
        """Exercise each CRUD route, including the empty delete response."""
        status, body, _ = await self._request(
            "POST",
            "/users",
            body=b'{"name":"Ada","email":"ada@example.test"}',
        )
        self.assertEqual(status, 201)
        self.assertEqual(
            json.loads(body),
            {"id": 1, "name": "Ada", "email": "ada@example.test"},
        )

        status, body, list_headers = await self._request("GET", "/users")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)), 1)

        status, body, headers = await self._request("HEAD", "/users")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertEqual(headers[b"content-length"], list_headers[b"content-length"])

        status, body, _ = await self._request("GET", "/users/1")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["name"], "Ada")

        status, body, _ = await self._request(
            "PUT",
            "/users/1",
            body=b'{"name":"Ada Lovelace","email":"ada@example.test"}',
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["name"], "Ada Lovelace")

        status, body, headers = await self._request("DELETE", "/users/1")
        self.assertEqual(status, 204)
        self.assertEqual(body, b"")
        self.assertNotIn(b"content-length", headers)

        status, body, _ = await self._request("GET", "/openapi.json")
        self.assertEqual(status, 200)
        delete_response = json.loads(body)["paths"]["/users/{user_id}"]["delete"][
            "responses"
        ]["204"]
        self.assertNotIn("content", delete_response)

        status, body, _ = await self._request("GET", "/users/1")
        self.assertEqual(status, 404)
        self.assertIn(b"not found", body)
