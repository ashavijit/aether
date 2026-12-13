# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Direct-dispatch HTTP/1.1 keep-alive asyncio server for Aether."""

from __future__ import annotations

import asyncio
import email.utils
import http
import importlib
import socket
import time
from typing import Protocol

from aether_http.asgi import ASGIAdapter
from aether_http.responses import Response, StreamingResponse

_STATUS_LINES: dict[int, bytes] = {
    status.value: f"HTTP/1.1 {status.value} {status.phrase}\r\n".encode("ascii")
    for status in http.HTTPStatus
}

_CACHED_DATE_SECOND = -1
_CACHED_DATE_HEADER = b""


def _date_header_bytes() -> bytes:
    global _CACHED_DATE_SECOND, _CACHED_DATE_HEADER
    now_sec = int(time.time())
    if now_sec != _CACHED_DATE_SECOND:
        formatted = email.utils.formatdate(now_sec, usegmt=True)
        _CACHED_DATE_SECOND = now_sec
        _CACHED_DATE_HEADER = f"date: {formatted}\r\n".encode("ascii")
    return _CACHED_DATE_HEADER


def _status_line(status_code: int) -> bytes:
    cached = _STATUS_LINES.get(status_code)
    if cached is not None:
        return cached
    return f"HTTP/1.1 {status_code} OK\r\n".encode("ascii")


class AetherHttpProtocol(asyncio.Protocol):
    """HTTP/1.1 keep-alive protocol dispatching directly to ``ASGIAdapter``."""

    def __init__(self, adapter: ASGIAdapter) -> None:
        """Bind ``adapter`` to handle parsed HTTP/1.1 requests."""
        self._adapter = adapter
        self._transport: asyncio.Transport | None = None
        self._buffer = bytearray()
        self._tasks: set[asyncio.Task[None]] = set()

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        """Record the accepted client TCP transport and enable TCP_NODELAY."""
        if isinstance(transport, asyncio.Transport):
            self._transport = transport
            sock = transport.get_extra_info("socket")
            if sock is not None:
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except OSError:
                    pass

    def data_received(self, data: bytes) -> None:
        """Accumulate incoming TCP bytes and dispatch complete HTTP/1.1 frames."""
        self._buffer.extend(data)
        self._drain_buffer()

    def connection_lost(self, exc: Exception | None) -> None:
        """Clear buffered data when the TCP connection closes."""
        del exc
        self._buffer.clear()

    def _drain_buffer(self) -> None:
        while True:
            header_end = self._buffer.find(b"\r\n\r\n")
            if header_end == -1:
                return
            header_block = bytes(self._buffer[:header_end])
            lines = header_block.split(b"\r\n")
            if not lines:
                return
            request_line = lines[0].split(b" ")
            if len(request_line) != 3:
                self._write_bad_request()
                return
            method = request_line[0].decode("ascii", errors="replace").upper()
            raw_target = request_line[1]
            version = request_line[2]
            headers: list[tuple[bytes, bytes]] = []
            content_length = 0
            connection_header = b""
            for raw_line in lines[1:]:
                colon = raw_line.find(b":")
                if colon == -1:
                    continue
                name = raw_line[:colon].strip().lower()
                value = raw_line[colon + 1 :].strip()
                headers.append((name, value))
                if name == b"content-length":
                    try:
                        content_length = max(0, int(value))
                    except ValueError:
                        self._write_bad_request()
                        return
                elif name == b"connection":
                    connection_header = value.lower()

            total_len = header_end + 4 + content_length
            if len(self._buffer) < total_len:
                return
            body = bytes(self._buffer[header_end + 4 : total_len])
            del self._buffer[:total_len]

            if b"?" in raw_target:
                raw_path, query_bytes = raw_target.split(b"?", 1)
            else:
                raw_path, query_bytes = raw_target, b""
            path = raw_path.decode("latin-1")
            close_after = connection_header == b"close" or (
                version == b"HTTP/1.0" and connection_header != b"keep-alive"
            )
            task = asyncio.create_task(
                self._handle_one(
                    method,
                    path,
                    query_bytes,
                    tuple(headers),
                    body,
                    close_after=close_after,
                )
            )
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
            if close_after:
                return

    async def _handle_one(
        self,
        method: str,
        path: str,
        query_bytes: bytes,
        headers: tuple[tuple[bytes, bytes], ...],
        body: bytes,
        *,
        close_after: bool,
    ) -> None:
        transport = self._transport
        if transport is None or transport.is_closing():
            return
        result = await self._adapter.handle_direct(
            method,
            path,
            query_string=query_bytes,
            headers=headers,
            body=body,
        )
        if isinstance(result, StreamingResponse):
            await self._write_streaming(transport, result, method=method)
        else:
            self._write_response(
                transport, result, method=method, close_after=close_after
            )
        if close_after and not transport.is_closing():
            transport.close()

    def _write_bad_request(self) -> None:
        transport = self._transport
        if transport is not None and not transport.is_closing():
            transport.write(
                b"HTTP/1.1 400 Bad Request\r\n"
                b"content-length: 11\r\n"
                b"connection: close\r\n\r\nBad Request"
            )
            transport.close()

    def _write_response(
        self,
        transport: asyncio.Transport,
        response: Response,
        *,
        method: str,
        close_after: bool,
    ) -> None:
        body = b"" if method == "HEAD" else response.body
        chunks: list[bytes] = [
            _status_line(response.status_code),
            _date_header_bytes(),
            f"content-length: {len(body)}\r\n".encode("ascii"),
        ]
        if close_after:
            chunks.append(b"connection: close\r\n")
        for name, value in response.headers:
            if name.lower() in {b"content-length", b"connection", b"date"}:
                continue
            chunks.append(name + b": " + value + b"\r\n")
        chunks.append(b"\r\n")
        if body:
            chunks.append(body)
        transport.write(b"".join(chunks))

    async def _write_streaming(
        self,
        transport: asyncio.Transport,
        response: StreamingResponse,
        *,
        method: str,
    ) -> None:
        chunks: list[bytes] = [
            _status_line(response.status_code),
            _date_header_bytes(),
            b"transfer-encoding: chunked\r\n",
            f"content-type: {response.media_type}\r\n".encode("latin-1"),
        ]
        for name, value in response.headers:
            chunks.append(name + b": " + value + b"\r\n")
        chunks.append(b"\r\n")
        transport.write(b"".join(chunks))
        if method != "HEAD":
            async for piece in response.content:
                if piece:
                    transport.write(
                        f"{len(piece):x}\r\n".encode("ascii") + piece + b"\r\n"
                    )
        transport.write(b"0\r\n\r\n")


class AetherHttpServer:
    """Async TCP HTTP/1.1 server wrapper around ``ASGIAdapter``."""

    def __init__(
        self,
        adapter: ASGIAdapter,
        *,
        host: str = "127.0.0.1",
        port: int = 8000,
    ) -> None:
        """Configure bind host, port, and target ``ASGIAdapter``."""
        self.adapter = adapter
        self.host = host
        self.port = port
        self._server: asyncio.Server | None = None

    @property
    def bound_port(self) -> int:
        """Return the active bound TCP port (helpful when ``port=0``)."""
        if self._server is None or not self._server.sockets:
            return self.port
        sockname = self._server.sockets[0].getsockname()
        return int(sockname[1])

    async def start(self) -> None:
        """Boot the application and bind the HTTP/1.1 listening socket."""
        await self.adapter._ensure_started()
        loop = asyncio.get_running_loop()

        def factory() -> asyncio.Protocol:
            return AetherHttpProtocol(self.adapter)

        self._server = await loop.create_server(
            factory,
            self.host,
            self.port,
            reuse_address=True,
        )

    async def close(self) -> None:
        """Close the listening socket and shut down the Aether application."""
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        await self.adapter.application.close()


async def serve_http(
    adapter: ASGIAdapter,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> None:
    """Run ``AetherHttpServer`` until cancelled."""
    server = AetherHttpServer(adapter, host=host, port=port)
    await server.start()
    stop_event = asyncio.Event()
    try:
        await stop_event.wait()
    finally:
        await server.close()


class _ReplySenderProtocol(Protocol):
    def send(
        self,
        status: int,
        headers: list[tuple[bytes, bytes]],
        body: bytes,
    ) -> None: ...


class _NativeServerProtocol(Protocol):
    @property
    def bound_port(self) -> int: ...

    def add_dynamic_route(
        self,
        method: str,
        path: str,
        route_id: int,
        needs_query: bool = True,
        needs_headers: bool = True,
        needs_body: bool = True,
    ) -> None: ...

    def start(
        self,
        host: str,
        port: int,
        call_soon_threadsafe: object,
        py_dispatch: object,
    ) -> int: ...

    def start_sync(
        self,
        host: str,
        port: int,
        py_sync_dispatch: object,
    ) -> int: ...

    def stop(self) -> None: ...


class RustHttpServer:
    """Tokio + Hyper HTTP/1.1 keep-alive server backed by ``aether_native``."""

    def __init__(
        self,
        adapter: ASGIAdapter,
        *,
        host: str = "127.0.0.1",
        port: int = 8000,
    ) -> None:
        """Configure bind host, port, and target ``ASGIAdapter``."""
        self.adapter = adapter
        self.host = host
        self.port = port
        self._native: _NativeServerProtocol | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def bound_port(self) -> int:
        """Return the active bound TCP port."""
        if self._native is None:
            return self.port
        return int(self._native.bound_port)

    async def start(self) -> None:
        """Boot the application and start the Rust Tokio/Hyper listener."""
        try:
            native_mod = importlib.import_module("aether_native")
        except ImportError as error:
            raise RuntimeError(
                "aether-native is required for RustHttpServer; "
                "install packages/native via maturin"
            ) from error
        await self.adapter._ensure_started()
        server_cls = native_mod.NativeHttpServer
        native_server: _NativeServerProtocol = server_cls()

        if self.adapter.supports_sync_fast_path:
            adapter = self.adapter
            compiled_routes = adapter.compile_sync_routes()
            for idx, compiled in enumerate(compiled_routes):
                native_server.add_dynamic_route(
                    compiled.method,
                    compiled.path,
                    idx,
                    needs_query=compiled.needs_query,
                    needs_headers=compiled.needs_headers,
                    needs_body=compiled.needs_body,
                )
            native_server.start_sync(self.host, self.port, adapter.handle_sync_fast)
            self._native = native_server
            return

        loop = asyncio.get_running_loop()

        async def _handle_and_reply(
            method: str,
            path: str,
            query: bytes,
            headers: list[tuple[bytes, bytes]],
            body: bytes,
            sender: _ReplySenderProtocol,
        ) -> None:
            result = await self.adapter.handle_direct(
                method,
                path,
                query_string=query,
                headers=tuple(headers),
                body=body,
            )
            if isinstance(result, StreamingResponse):
                chunks: list[bytes] = []
                async for piece in result.content:
                    chunks.append(piece)
                resp_headers: list[tuple[bytes, bytes]] = [
                    (b"content-type", result.media_type.encode("latin-1")),
                    *result.headers,
                ]
                sender.send(result.status_code, resp_headers, b"".join(chunks))
            else:
                sender.send(
                    result.status_code,
                    list(result.headers),
                    b"" if method == "HEAD" else result.body,
                )

        def _schedule(
            method: str,
            path: str,
            query: bytes,
            headers: list[tuple[bytes, bytes]],
            body: bytes,
            sender: _ReplySenderProtocol,
        ) -> None:
            task = loop.create_task(
                _handle_and_reply(method, path, query, headers, body, sender)
            )
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

        native_server.start(self.host, self.port, loop.call_soon_threadsafe, _schedule)
        self._native = native_server

    async def close(self) -> None:
        """Stop the Rust Tokio/Hyper server and close the Aether application."""
        if self._native is not None:
            self._native.stop()
            self._native = None
        await self.adapter.application.close()


async def serve_rust_http(
    adapter: ASGIAdapter,
    *,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> None:
    """Run ``RustHttpServer`` until cancelled."""
    server = RustHttpServer(adapter, host=host, port=port)
    await server.start()
    stop_event = asyncio.Event()
    try:
        await stop_event.wait()
    finally:
        await server.close()


__all__ = [
    "AetherHttpProtocol",
    "AetherHttpServer",
    "RustHttpServer",
    "serve_http",
    "serve_rust_http",
]
