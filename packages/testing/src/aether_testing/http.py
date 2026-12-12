# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""In-process ASGI HTTP test client and response helpers."""

from __future__ import annotations

import asyncio
import json as json_lib
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlencode

_MISSING = object()

ASGIReceive = Callable[[], Awaitable[dict[str, object]]]
ASGISend = Callable[[dict[str, object]], Awaitable[None]]


class ASGIApp(Protocol):
    """Structural protocol for ASGI 3.0 application callables."""

    async def __call__(
        self,
        scope: dict[str, object],
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        """Handle a single ASGI connection or lifespan event."""


@dataclass(frozen=True, slots=True)
class TestResponse:
    """Captured HTTP response returned by ``TestHttpClient``."""

    status_code: int
    body: bytes
    headers: dict[str, str]

    @property
    def text(self) -> str:
        """Decode the response body as UTF-8 text."""
        return self.body.decode("utf-8")

    def json(self) -> object:
        """Parse and return the response body as decoded JSON."""
        return json_lib.loads(self.body)


class TestHttpClient:
    """In-process ASGI HTTP client for end-to-end controller testing."""

    def __init__(self, app: ASGIApp) -> None:
        """Bind a test HTTP client to an ASGI application callable."""
        self._app = app
        self._lifespan_in: asyncio.Queue[dict[str, object]] | None = None
        self._lifespan_out: asyncio.Queue[dict[str, object]] | None = None
        self._lifespan_task: asyncio.Task[None] | None = None

    async def __aenter__(self) -> TestHttpClient:
        """Send an ASGI lifespan startup event when entering a context."""
        self._lifespan_in = asyncio.Queue()
        self._lifespan_out = asyncio.Queue()
        self._lifespan_task = asyncio.create_task(
            self._app(
                {"type": "lifespan"}, self._lifespan_in.get, self._lifespan_out.put
            )
        )
        await self._lifespan_in.put({"type": "lifespan.startup"})
        message = await self._lifespan_out.get()
        if message.get("type") != "lifespan.startup.complete":
            await self._cancel_lifespan()
            raise RuntimeError(f"ASGI lifespan startup failed: {message}")
        return self

    async def __aexit__(self, *_: object) -> None:
        """Send an ASGI lifespan shutdown event when leaving a context."""
        if self._lifespan_in is None or self._lifespan_out is None:
            return
        try:
            await self._lifespan_in.put({"type": "lifespan.shutdown"})
            message = await self._lifespan_out.get()
            if message.get("type") != "lifespan.shutdown.complete":
                raise RuntimeError(f"ASGI lifespan shutdown failed: {message}")
            if self._lifespan_task is not None:
                await self._lifespan_task
        finally:
            await self._cancel_lifespan()

    async def _cancel_lifespan(self) -> None:
        if self._lifespan_task is not None and not self._lifespan_task.done():
            self._lifespan_task.cancel()
            try:
                await self._lifespan_task
            except asyncio.CancelledError:
                pass
        self._lifespan_task = None
        self._lifespan_in = None
        self._lifespan_out = None

    async def request(
        self,
        method: str,
        path: str,
        *,
        json: object = _MISSING,
        body: bytes | str | None = None,
        headers: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
    ) -> TestResponse:
        """Dispatch an HTTP request through the ASGI app and capture the response."""
        raw_headers: list[tuple[bytes, bytes]] = [
            (key.lower().encode("latin-1"), value.encode("latin-1"))
            for key, value in (headers or {}).items()
        ]
        if json is not _MISSING:
            if body is not None:
                raise ValueError("Specify either 'json' or 'body', not both")
            payload = json_lib.dumps(json).encode("utf-8")
            if not any(name == b"content-type" for name, _ in raw_headers):
                raw_headers.append((b"content-type", b"application/json"))
        elif isinstance(body, str):
            payload = body.encode("utf-8")
        elif body is not None:
            payload = body
        else:
            payload = b""

        route_path, _, existing_query = path.partition("?")
        if query:
            encoded_query = urlencode(query)
            query_bytes = (
                f"{existing_query}&{encoded_query}" if existing_query else encoded_query
            ).encode("latin-1")
        else:
            query_bytes = existing_query.encode("latin-1")

        incoming = [{"type": "http.request", "body": payload, "more_body": False}]
        outgoing: list[dict[str, object]] = []

        async def receive() -> dict[str, object]:
            if incoming:
                return incoming.pop(0)
            return {"type": "http.disconnect"}

        async def send(message: dict[str, object]) -> None:
            outgoing.append(message)

        scope: dict[str, object] = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "path": route_path or "/",
            "query_string": query_bytes,
            "headers": raw_headers,
        }
        await self._app(scope, receive, send)
        return _parse_response(outgoing)

    async def get(
        self,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
    ) -> TestResponse:
        """Send an HTTP GET request."""
        return await self.request("GET", path, headers=headers, query=query)

    async def post(
        self,
        path: str,
        *,
        json: object = _MISSING,
        body: bytes | str | None = None,
        headers: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
    ) -> TestResponse:
        """Send an HTTP POST request."""
        return await self.request(
            "POST", path, json=json, body=body, headers=headers, query=query
        )

    async def put(
        self,
        path: str,
        *,
        json: object = _MISSING,
        body: bytes | str | None = None,
        headers: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
    ) -> TestResponse:
        """Send an HTTP PUT request."""
        return await self.request(
            "PUT", path, json=json, body=body, headers=headers, query=query
        )

    async def patch(
        self,
        path: str,
        *,
        json: object = _MISSING,
        body: bytes | str | None = None,
        headers: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
    ) -> TestResponse:
        """Send an HTTP PATCH request."""
        return await self.request(
            "PATCH", path, json=json, body=body, headers=headers, query=query
        )

    async def delete(
        self,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
    ) -> TestResponse:
        """Send an HTTP DELETE request."""
        return await self.request("DELETE", path, headers=headers, query=query)

    async def head(
        self,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
    ) -> TestResponse:
        """Send an HTTP HEAD request."""
        return await self.request("HEAD", path, headers=headers, query=query)

    async def options(
        self,
        path: str,
        *,
        headers: Mapping[str, str] | None = None,
        query: Mapping[str, str] | None = None,
    ) -> TestResponse:
        """Send an HTTP OPTIONS request."""
        return await self.request("OPTIONS", path, headers=headers, query=query)

    def websocket(self, path: str = "/ws") -> TestWebSocketSession:
        """Open an in-process ASGI WebSocket session context manager."""
        return TestWebSocketSession(self._app, path)


class TestWebSocketSession:
    """In-process ASGI WebSocket test client."""

    def __init__(self, app: ASGIApp, path: str) -> None:
        """Bind a WebSocket test session to ``app`` and ``path``."""
        self._app = app
        self._path = path
        self._in_queue: asyncio.Queue[dict[str, object]] = asyncio.Queue()
        self._out_queue: asyncio.Queue[dict[str, object]] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None

    async def __aenter__(self) -> TestWebSocketSession:
        """Start the WebSocket ASGI task and await ``websocket.accept``."""
        scope: dict[str, object] = {
            "type": "websocket",
            "asgi": {"version": "3.0"},
            "path": self._path,
            "headers": [],
        }
        self._task = asyncio.create_task(
            self._app(scope, self._in_queue.get, self._out_queue.put)
        )
        await self._in_queue.put({"type": "websocket.connect"})
        event = await self._out_queue.get()
        if event.get("type") != "websocket.accept":
            raise RuntimeError(f"WebSocket handshake failed: {event}")
        return self

    async def __aexit__(self, *_: object) -> None:
        """Send ``websocket.disconnect`` and await handler completion."""
        await self._in_queue.put({"type": "websocket.disconnect", "code": 1000})
        if self._task is not None:
            await self._task

    async def send_json(self, data: object) -> None:
        """Send a JSON-serialized text frame to the WebSocket gateway."""
        await self._in_queue.put(
            {"type": "websocket.receive", "text": json_lib.dumps(data)}
        )

    async def receive_json(self) -> object:
        """Receive and decode one JSON text frame from the WebSocket gateway."""
        event = await self._out_queue.get()
        if event.get("type") != "websocket.send":
            raise RuntimeError(f"Unexpected WebSocket frame: {event}")
        return json_lib.loads(str(event.get("text", "")))


def _parse_response(messages: list[dict[str, object]]) -> TestResponse:
    status_code = 500
    response_headers: dict[str, str] = {}
    chunks: list[bytes] = []
    for message in messages:
        msg_type = message.get("type")
        if msg_type == "http.response.start":
            raw_status = message.get("status", 500)
            status_code = int(raw_status) if isinstance(raw_status, int) else 500
            raw_headers = message.get("headers", ())
            if isinstance(raw_headers, (list, tuple)):
                for item in raw_headers:
                    if (
                        isinstance(item, (list, tuple))
                        and len(item) == 2
                        and isinstance(item[0], bytes)
                        and isinstance(item[1], bytes)
                    ):
                        response_headers[item[0].decode("latin-1").lower()] = item[
                            1
                        ].decode("latin-1")
        elif msg_type == "http.response.body":
            chunk = message.get("body", b"")
            if isinstance(chunk, bytes):
                chunks.append(chunk)
    return TestResponse(
        status_code=status_code,
        body=b"".join(chunks),
        headers=response_headers,
    )


__all__ = ["ASGIApp", "TestHttpClient", "TestResponse", "TestWebSocketSession"]
