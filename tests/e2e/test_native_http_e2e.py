# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import unittest
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from aether import Application, Module
from aether_cli.parser import make_parser
from aether_http import (
    AetherHttpServer,
    ASGIAdapter,
    Body,
    Controller,
    Get,
    Param,
    Post,
    Query,
    StreamingResponse,
)
from aether_http.exceptions import HTTPException
from aether_http.routing import Router


@dataclass(frozen=True, slots=True)
class _EchoPayload:
    message: str


class NativeHttpEngineE2ETests(unittest.IsolatedAsyncioTestCase):
    async def test_radix_router_and_direct_dispatch(self) -> None:
        @Controller("/api")
        class SampleController:
            @Get("/ping")
            async def ping(self) -> dict[str, str]:
                return {"pong": "ok"}

            @Get("/users/{user_id}")
            async def get_user(
                self, user_id: Annotated[int, Param()]
            ) -> dict[str, int]:
                return {"user_id": user_id}

            @Get("/users/{id}/posts")
            async def user_posts(
                self,
                id: Annotated[str, Param()],
                limit: Annotated[int, Query()] = 5,
            ) -> dict[str, object]:
                return {"id": id, "limit": limit}

            @Post("/echo")
            async def echo(
                self, payload: Annotated[_EchoPayload, Body()]
            ) -> dict[str, str]:
                return {"echo": payload.message}

            @Get("/stream")
            async def stream(self) -> StreamingResponse:
                async def gen() -> AsyncIterator[bytes]:
                    yield b"part1-"
                    yield b"part2"

                return StreamingResponse(gen())

        @Module(controllers=[SampleController])
        class SampleModule:
            pass

        app = Application(SampleModule)
        adapter = ASGIAdapter(app)
        try:
            # Direct dispatch (static, dynamic, overlapping params, POST, HEAD, 405)
            r_ping = await adapter.handle_direct("GET", "/api/ping")
            self.assertEqual(r_ping.status_code, 200)
            self.assertIn(b'"pong"', r_ping.body)

            r_head = await adapter.handle_direct("HEAD", "/api/ping")
            self.assertEqual(r_head.status_code, 200)

            r_user = await adapter.handle_direct("GET", "/api/users/7")
            self.assertEqual(r_user.status_code, 200)
            self.assertIn(b"7", r_user.body)

            r_posts = await adapter.handle_direct(
                "GET", "/api/users/alice/posts", query_string=b"limit=12"
            )
            self.assertEqual(r_posts.status_code, 200)
            self.assertIn(b"12", r_posts.body)

            r_post = await adapter.handle_direct(
                "POST", "/api/echo", body=b'{"message":"fast"}'
            )
            self.assertEqual(r_post.status_code, 201)
            self.assertIn(b"fast", r_post.body)

            r_405 = await adapter.handle_direct("DELETE", "/api/ping")
            self.assertEqual(r_405.status_code, 405)

            r_404 = await adapter.handle_direct("GET", "/api/missing/route")
            self.assertEqual(r_404.status_code, 404)

            router = Router.from_application(app)
            with self.assertRaises(HTTPException) as ctx405:
                router.match("POST", "/api/users/7")
            self.assertEqual(ctx405.exception.status_code, 405)
        finally:
            await app.close()

    async def test_live_http11_keepalive_server_and_streaming(self) -> None:
        @Controller("/")
        class TcpController:
            @Get("/ping")
            async def ping(self) -> dict[str, bool]:
                return {"ok": True}

            @Post("/echo")
            async def echo(
                self, payload: Annotated[_EchoPayload, Body()]
            ) -> dict[str, str]:
                return {"echo": payload.message}

            @Get("/stream")
            async def stream(self) -> StreamingResponse:
                async def gen() -> AsyncIterator[bytes]:
                    yield b"hello "
                    yield b"world"

                return StreamingResponse(gen())

        @Module(controllers=[TcpController])
        class TcpModule:
            pass

        server = AetherHttpServer(
            ASGIAdapter(Application(TcpModule)), host="127.0.0.1", port=0
        )
        await server.start()
        try:
            reader, writer = await asyncio.open_connection(
                "127.0.0.1", server.bound_port
            )
            try:
                # 1. Keep-alive GET + POST over the exact same TCP connection
                writer.write(b"GET /ping HTTP/1.1\r\nHost: localhost\r\n\r\n")
                await writer.drain()
                raw_get = await reader.readuntil(b"}")
                # Read until closing brace of JSON response
                self.assertIn(b"HTTP/1.1 200 OK", raw_get)
                self.assertIn(b"true", raw_get)

                post_body = b'{"message":"keepalive"}'
                writer.write(
                    b"POST /echo HTTP/1.1\r\nHost: localhost\r\n"
                    + f"Content-Length: {len(post_body)}\r\n\r\n".encode("ascii")
                    + post_body
                )
                await writer.drain()
                raw_post = await reader.readuntil(b"}")
                self.assertIn(b"HTTP/1.1 201 Created", raw_post)
                self.assertIn(b"keepalive", raw_post)

                # 2. Chunked streaming + connection close
                writer.write(
                    b"GET /stream HTTP/1.1\r\n"
                    b"Host: localhost\r\n"
                    b"Connection: close\r\n\r\n"
                )
                await writer.drain()
                raw_stream = await reader.read()
                self.assertIn(b"transfer-encoding: chunked", raw_stream)
                self.assertIn(b"hello ", raw_stream)
                self.assertIn(b"world", raw_stream)
            finally:
                writer.close()
                await writer.wait_closed()

            # 3. Malformed HTTP request returns 400 Bad Request
            r2, w2 = await asyncio.open_connection("127.0.0.1", server.bound_port)
            try:
                w2.write(b"BADLINE\r\n\r\n")
                await w2.drain()
                bad_resp = await r2.read()
                self.assertIn(b"400 Bad Request", bad_resp)
            finally:
                w2.close()
                await w2.wait_closed()
        finally:
            await server.close()

    def test_cli_engine_flag_parsed(self) -> None:
        parser = make_parser()
        args = parser.parse_args(["start", "--engine", "native"])
        self.assertEqual(args.engine, "native")

    async def test_server_head_bad_content_length_and_cli_native_errors(self) -> None:
        @Controller("/")
        class HeadController:
            @Get("/ping")
            async def ping(self) -> dict[str, bool]:
                return {"ok": True}

            @Get("/stream")
            async def stream(self) -> StreamingResponse:
                async def gen() -> AsyncIterator[bytes]:
                    yield b"x"

                return StreamingResponse(gen())

        @Module(controllers=[HeadController])
        class HeadModule:
            pass

        server = AetherHttpServer(
            ASGIAdapter(Application(HeadModule)), host="127.0.0.1", port=0
        )
        await server.start()
        try:
            r1, w1 = await asyncio.open_connection("127.0.0.1", server.bound_port)
            try:
                w1.write(b"HEAD /ping HTTP/1.1\r\nHost: localhost\r\n\r\n")
                await w1.drain()
                raw1 = await r1.readuntil(b"\r\n\r\n")
                self.assertIn(b"200 OK", raw1)

                w1.write(
                    b"HEAD /stream HTTP/1.1\r\n"
                    b"Host: localhost\r\n"
                    b"Connection: close\r\n\r\n"
                )
                await w1.drain()
                raw2 = await r1.read()
                self.assertIn(b"transfer-encoding: chunked", raw2)
            finally:
                w1.close()
                await w1.wait_closed()

            r2, w2 = await asyncio.open_connection("127.0.0.1", server.bound_port)
            try:
                w2.write(
                    b"POST /ping HTTP/1.1\r\n"
                    b"Host: localhost\r\n"
                    b"Content-Length: invalid\r\n\r\n"
                )
                await w2.drain()
                raw3 = await r2.read()
                self.assertIn(b"400 Bad Request", raw3)
            finally:
                w2.close()
                await w2.wait_closed()
        finally:
            await server.close()

        from aether_cli.commands.server import _run_native
        from aether_config import ProjectConfig, ServerSettings

        bad_cfg = ProjectConfig(
            application="invalid_target",
            environment="development",
            server=ServerSettings(),
        )
        with self.assertRaises(ValueError):
            _run_native(bad_cfg)

        not_adapter_cfg = ProjectConfig(
            application="aether_http:Request",
            environment="development",
            server=ServerSettings(),
        )
        with self.assertRaises(TypeError):
            _run_native(not_adapter_cfg)

    async def test_rust_http_server_and_native_router(self) -> None:
        try:
            import aether_native
        except ImportError:
            self.skipTest("aether_native Rust extension not built")

        from aether_http import RustHttpServer

        native_router = aether_native.NativeRouter()
        native_router.add_route("GET", "/users/{id}", 1)
        matched = native_router.match_route("GET", "/users/42")
        self.assertIsNotNone(matched)
        assert matched is not None
        self.assertEqual(matched[0], 1)
        self.assertEqual(dict(matched[1]), {"id": "42"})
        self.assertIsNone(native_router.match_route("GET", "/missing"))

        @Controller("/")
        class RustController:
            @Get("/ping")
            async def ping(self) -> dict[str, bool]:
                return {"rust": True}

            @Post("/echo")
            async def echo(
                self, payload: Annotated[_EchoPayload, Body()]
            ) -> dict[str, str]:
                return {"echo": payload.message}

        @Module(controllers=[RustController])
        class RustModule:
            pass

        server = RustHttpServer(
            ASGIAdapter(Application(RustModule)), host="127.0.0.1", port=0
        )
        await server.start()
        try:
            reader, writer = await asyncio.open_connection(
                "127.0.0.1", server.bound_port
            )
            try:
                writer.write(b"GET /ping HTTP/1.1\r\nHost: localhost\r\n\r\n")
                await writer.drain()
                raw_get = await reader.readuntil(b"}")
                self.assertIn(b"HTTP/1.1 200 OK", raw_get)
                self.assertIn(b"true", raw_get)

                post_body = b'{"message":"tokio"}'
                writer.write(
                    b"POST /echo HTTP/1.1\r\n"
                    b"Host: localhost\r\n"
                    b"Connection: close\r\n"
                    + f"Content-Length: {len(post_body)}\r\n\r\n".encode("ascii")
                    + post_body
                )
                await writer.drain()
                raw_post = await reader.read()
                self.assertIn(b"HTTP/1.1 201 Created", raw_post)
                self.assertIn(b"tokio", raw_post)
            finally:
                writer.close()
                await writer.wait_closed()
        finally:
            await server.close()

        parser = make_parser()
        args = parser.parse_args(["start", "--engine", "rust"])
        self.assertEqual(args.engine, "rust")

    async def test_rust_native_api_example_app(self) -> None:
        try:
            import aether_native  # noqa: F401
        except ImportError:
            self.skipTest("aether_native Rust extension not built")

        from aether_config import ProjectConfig
        from aether_http import RustHttpServer

        from examples.rust_native_api.main import create_app

        cfg = ProjectConfig.load(
            file="examples/rust_native_api/aether.config.json", env_prefix="AETHER"
        )
        self.assertEqual(cfg.application, "examples.rust_native_api.main:app")

        server = RustHttpServer(create_app(), host="127.0.0.1", port=0)
        await server.start()
        try:
            reader, writer = await asyncio.open_connection(
                "127.0.0.1", server.bound_port
            )
            try:
                post_body = b'{"sku":"rust-book","quantity":3}'
                writer.write(
                    b"POST /orders HTTP/1.1\r\nHost: localhost\r\n"
                    + f"Content-Length: {len(post_body)}\r\n\r\n".encode("ascii")
                    + post_body
                )
                await writer.drain()
                raw_create = await reader.readuntil(b"}")
                self.assertIn(b"201 Created", raw_create)
                self.assertIn(b"rust-book", raw_create)

                writer.write(
                    b"GET /orders/1 HTTP/1.1\r\n"
                    b"Host: localhost\r\n"
                    b"Connection: close\r\n\r\n"
                )
                await writer.drain()
                raw_get = await reader.read()
                self.assertIn(b"200 OK", raw_get)
                self.assertIn(b"rust-book", raw_get)
            finally:
                writer.close()
                await writer.wait_closed()
        finally:
            await server.close()
