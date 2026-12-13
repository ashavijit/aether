# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import json
import unittest

from aether import Application, Module
from aether_core import ApplicationState
from aether_http import ASGIAdapter


@Module()
class EmptyModule:
    pass


class ASGIAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_lifespan_manages_application(self) -> None:
        app = Application.create(EmptyModule)
        adapter = ASGIAdapter(app)
        messages: list[dict[str, object]] = [
            {"type": "lifespan.startup"},
            {"type": "lifespan.shutdown"},
        ]
        sent: list[dict[str, object]] = []

        async def receive() -> dict[str, object]:
            return messages.pop(0)

        async def send(message: dict[str, object]) -> None:
            sent.append(message)

        await adapter({"type": "lifespan"}, receive, send)

        self.assertEqual(
            [message["type"] for message in sent],
            ["lifespan.startup.complete", "lifespan.shutdown.complete"],
        )
        self.assertIs(app.state, ApplicationState.CLOSED)

    async def test_http_returns_not_found_until_routes_exist(self) -> None:
        adapter = ASGIAdapter(Application.create(EmptyModule))
        sent: list[dict[str, object]] = []

        async def receive() -> dict[str, object]:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict[str, object]) -> None:
            sent.append(message)

        await adapter({"type": "http", "method": "GET", "path": "/"}, receive, send)

        self.assertEqual(sent[0]["status"], 404)
        body = sent[1]["body"]
        assert isinstance(body, (bytes, bytearray, str))
        self.assertEqual(json.loads(body), {"detail": "Not Found"})
