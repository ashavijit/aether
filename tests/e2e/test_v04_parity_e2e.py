# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import io
import unittest
from collections.abc import Awaitable, Callable
from contextlib import redirect_stdout
from dataclasses import dataclass
from typing import Annotated

from aether import (
    Application,
    Injectable,
    Memoize,
    Module,
    Optional,
    Provider,
    Timeout,
    forward_ref,
)
from aether_cli import main as cli_main
from aether_events import (
    ClientRegistration,
    ClientsModule,
    EventPattern,
    InMemoryClientProxy,
    MessagePattern,
    TcpClientProxy,
    TcpServer,
    Transport,
)
from aether_http import (
    APP_FILTER,
    APP_GUARD,
    APP_INTERCEPTOR,
    APP_PIPE,
    ApiExcludeEndpoint,
    ApiHeader,
    ApiProperty,
    ApiQuery,
    ApiTags,
    ASGIAdapter,
    Catch,
    ClassSerializerInterceptor,
    Controller,
    CSRFMiddleware,
    Deprecated,
    Exclude,
    ExecutionContext,
    Expose,
    FileField,
    FileInterceptor,
    Get,
    Idempotent,
    LowercasePipe,
    MiddlewareConsumer,
    MiddlewareRouteSpec,
    NotFoundException,
    PermissionsGuard,
    Post,
    Request,
    RequirePermissions,
    SecurityHeadersMiddleware,
    SubscribeMessage,
    Transform,
    TrimPipe,
    UploadedFile,
    UseGuards,
    UseInterceptors,
    UsePipes,
    WebSocketGateway,
    WebSocketRoomManager,
    WebSocketSession,
    create_param_decorator,
)
from aether_http.middleware import NextMiddleware
from aether_http.responses import Response
from aether_jobs import Job, Process, Processor, QueueModule, QueueService
from aether_testing import TestHttpClient


class MissingDependency:
    pass


@Injectable()
class OptionalConsumer:
    def __init__(
        self,
        missing: Annotated[MissingDependency | None, Optional()] = None,
    ) -> None:
        self.missing = missing


CurrentUser = create_param_decorator(
    lambda data, ctx: (
        ctx.switch_to_http().get_request().headers.get("x-user", str(data or "anon"))
    )
)


@dataclass(frozen=True, slots=True)
class UserView:
    username: Annotated[str, Transform(lambda value: str(value).upper())]
    email: Annotated[
        str,
        Expose("contact_email"),
        ApiProperty(description="Email", example="a@b.c"),
    ]
    password_hash: Annotated[str, Exclude()]


class V04NestParityE2ETests(unittest.IsolatedAsyncioTestCase):
    async def test_optional_di_and_forward_ref_modules(self) -> None:
        @Module(
            imports=[forward_ref(lambda: ModuleB)],
            providers=[OptionalConsumer],
            exports=[OptionalConsumer],
        )
        class ModuleA:
            pass

        @Module(imports=[forward_ref(lambda: ModuleA)])
        class ModuleB:
            pass

        app = Application(ModuleA)
        await app.start()
        try:
            consumer = await app.resolve(OptionalConsumer)
            self.assertIsNone(consumer.missing)
        finally:
            await app.close()

    async def test_http_enhancers_serializer_security_and_openapi(
        self,
    ) -> None:
        class PathTagMiddleware:
            async def handle(
                self, request: Request, next_handler: NextMiddleware
            ) -> Response:
                response = await next_handler()
                if isinstance(response, Response):
                    return Response(
                        body=response.body,
                        status_code=response.status_code,
                        headers=(*response.headers, (b"x-scoped-mw", b"yes")),
                    )
                return Response(status_code=200)

        class AllowUserGuard:
            def can_activate(self, context: ExecutionContext) -> bool:
                req = context.switch_to_http().get_request()
                return req.headers.get("x-deny") != "1"

        class HeaderTagInterceptor:
            async def intercept(
                self,
                request: Request,
                next_handler: Callable[[], Awaitable[object]],
            ) -> object:
                del request
                return await next_handler()

        @Catch(ValueError)
        class ValueErrorFilter:
            def catch(self, error: ValueError, request: Request) -> Response:
                del request
                return Response(body=str(error).encode("utf-8"), status_code=418)

        @ApiTags("Users")
        @Controller("/users")
        class UsersController:
            @Get("/me")
            @ApiQuery("verbose", description="Include profile", required=False)
            @ApiHeader("x-user", description="Current user header")
            @UseInterceptors(ClassSerializerInterceptor)
            async def me(
                self,
                user: Annotated[str, CurrentUser("guest")],
            ) -> UserView:
                return UserView(
                    username=user,
                    email="alice@example.com",
                    password_hash="secret",
                )

            @Get("/hidden")
            @ApiExcludeEndpoint()
            async def hidden(self) -> dict[str, str]:
                return {"hidden": "true"}

            @Get("/boom")
            async def boom(self) -> dict[str, str]:
                raise ValueError("custom filter caught")

            @Get("/missing")
            async def missing(self) -> dict[str, str]:
                raise NotFoundException("Item not found")

            @Post("/upload")
            @UseInterceptors(
                FileInterceptor(
                    "avatar",
                    max_bytes=64,
                    allowed_types=("text/plain",),
                    required=True,
                )
            )
            async def upload(
                self,
                avatar: Annotated[UploadedFile, FileField("avatar")],
            ) -> dict[str, object]:
                return {
                    "filename": avatar.filename,
                    "size": avatar.size,
                    "text": avatar.data.decode("utf-8"),
                }

        @Module(
            controllers=[UsersController],
            providers=[
                Provider(provide=APP_GUARD, use_value=AllowUserGuard()),
                Provider(provide=APP_PIPE, use_value=TrimPipe()),
                Provider(provide=APP_INTERCEPTOR, use_value=HeaderTagInterceptor()),
                Provider(provide=APP_FILTER, use_value=ValueErrorFilter()),
            ],
        )
        class AppModule:
            def configure(self, consumer: MiddlewareConsumer) -> None:
                consumer.apply(PathTagMiddleware()).exclude("/users/hidden").for_routes(
                    MiddlewareRouteSpec(path="/users")
                )

        adapter = ASGIAdapter(Application(AppModule))
        adapter.enable_problem_details()
        adapter.use_global_pipes(LowercasePipe())
        adapter.use(
            SecurityHeadersMiddleware(content_security_policy="default-src 'self'")
        )
        adapter.use(CSRFMiddleware())

        async with TestHttpClient(adapter) as client:
            # 1. Custom param, serializer, security headers, CSRF, scoped middleware
            me_res = await client.get("/users/me", headers={"x-user": "  Alice  "})
            self.assertEqual(me_res.status_code, 200)
            self.assertEqual(
                me_res.json(),
                {"username": "ALICE", "contact_email": "alice@example.com"},
            )
            self.assertEqual(me_res.headers.get("x-scoped-mw"), "yes")
            self.assertEqual(me_res.headers.get("x-content-type-options"), "nosniff")
            self.assertEqual(
                me_res.headers.get("content-security-policy"), "default-src 'self'"
            )
            set_cookie = me_res.headers.get("set-cookie", "")
            self.assertIn("csrftoken=", set_cookie)
            csrf_token = set_cookie.split("csrftoken=", 1)[1].split(";", 1)[0]

            # 2. MiddlewareConsumer exclusion
            hidden_res = await client.get("/users/hidden")
            self.assertEqual(hidden_res.status_code, 200)
            self.assertIsNone(hidden_res.headers.get("x-scoped-mw"))

            # 3. APP_GUARD denial + RFC 9457 Problem Details
            denied_res = await client.get("/users/me", headers={"x-deny": "1"})
            self.assertEqual(denied_res.status_code, 403)
            self.assertIn(
                "application/problem+json",
                denied_res.headers.get("content-type", ""),
            )
            denied_payload = denied_res.json()
            assert isinstance(denied_payload, dict)
            self.assertEqual(denied_payload["title"], "Forbidden")

            missing_res = await client.get("/users/missing")
            self.assertEqual(missing_res.status_code, 404)
            missing_payload = missing_res.json()
            assert isinstance(missing_payload, dict)
            self.assertEqual(missing_payload["detail"], "Item not found")

            # 4. APP_FILTER catches ValueError
            boom_res = await client.get("/users/boom")
            self.assertEqual(boom_res.status_code, 418)
            self.assertEqual(boom_res.text, "custom filter caught")

            # 5. CSRF blocks POST without matching token
            no_csrf = await client.post("/users/upload", body=b"")
            self.assertEqual(no_csrf.status_code, 403)

            # 6. Multipart File upload + FileInterceptor
            boundary = "----AetherBoundary"
            multipart_body = (
                f"--{boundary}\r\n"
                'Content-Disposition: form-data; name="avatar"; filename="note.txt"\r\n'
                "Content-Type: text/plain\r\n\r\n"
                "hello upload\r\n"
                f"--{boundary}--\r\n"
            ).encode()
            upload_res = await client.post(
                "/users/upload",
                body=multipart_body,
                headers={
                    "content-type": f"multipart/form-data; boundary={boundary}",
                    "cookie": f"csrftoken={csrf_token}",
                    "x-csrf-token": csrf_token,
                },
            )
            self.assertEqual(upload_res.status_code, 201)
            self.assertEqual(
                upload_res.json(),
                {"filename": "note.txt", "size": 12, "text": "hello upload"},
            )

            # 7. OpenAPI reflects @ApiTags, @ApiQuery, @ApiHeader, @ApiExcludeEndpoint
            doc = (await client.get("/openapi.json")).json()
            assert isinstance(doc, dict)
            paths = doc["paths"]
            assert isinstance(paths, dict)
            self.assertNotIn("/users/hidden", paths)
            me_path = paths["/users/me"]
            assert isinstance(me_path, dict)
            me_op = me_path["get"]
            assert isinstance(me_op, dict)
            self.assertIn("Users", me_op["tags"])
            param_names = {p["name"] for p in me_op["parameters"]}
            self.assertIn("verbose", param_names)
            self.assertIn("x-user", param_names)

    async def test_job_queue_and_retries(self) -> None:
        seen: list[str] = []

        @Processor("emails")
        class EmailProcessor:
            def __init__(self) -> None:
                self.failures = 0

            @Process("welcome")
            async def handle_welcome(self, job: Job) -> str:
                if self.failures == 0:
                    self.failures += 1
                    raise RuntimeError("transient smtp error")
                seen.append(str(job.payload))
                return f"sent:{job.payload}"

            @Process("always_fail")
            async def handle_fail(self, job: Job) -> str:
                del job
                raise RuntimeError("permanent")

        @Module(
            imports=[
                QueueModule.for_root(processors=[EmailProcessor], retry_delay=0.001)
            ]
        )
        class JobsAppModule:
            pass

        app = Application(JobsAppModule)
        await app.start()
        try:
            queue = await app.resolve(QueueService)
            await queue.enqueue(
                "emails", "welcome", "alice@example.com", max_attempts=2
            )
            await queue.enqueue("emails", "always_fail", "bad", max_attempts=1)
            await asyncio.sleep(0.05)
            self.assertEqual(seen, ["alice@example.com"])
            dead = queue.dead_letters("emails")
            self.assertEqual(len(dead), 1)
            self.assertEqual(dead[0].name, "always_fail")
        finally:
            await app.close()

    async def test_microservice_tcp_and_in_memory_transports(self) -> None:
        events_seen: list[object] = []

        class MathHandler:
            @MessagePattern("math.add")
            def add(self, payload: dict[str, int]) -> int:
                return payload["a"] + payload["b"]

            @EventPattern("audit.logged")
            def on_audit(self, payload: object) -> None:
                events_seen.append(payload)

        server = TcpServer(port=0)
        server.register_handler_object(MathHandler())
        await server.start()
        try:
            client = TcpClientProxy(port=server.bound_port)
            total = await client.send("math.add", {"a": 4, "b": 6})
            self.assertEqual(total, 10)
            await client.emit("audit.logged", {"ok": True})
            await asyncio.sleep(0.02)
            self.assertEqual(events_seen, [{"ok": True}])
            await client.close()
        finally:
            await server.stop()

        @Module(
            imports=[
                ClientsModule.register(
                    ClientRegistration(token="INMEM", transport=Transport.IN_MEMORY)
                )
            ]
        )
        class ClientAppModule:
            pass

        app = Application(ClientAppModule)
        await app.start()
        try:
            proxy = await app.resolve("INMEM")
            self.assertIsInstance(proxy, InMemoryClientProxy)
        finally:
            await app.close()

    async def test_websocket_rooms_and_guards_pipes(self) -> None:
        class WsGuard:
            def can_activate(self, session: WebSocketSession) -> bool:
                return session.scope.get("allow", True) is True

        @WebSocketGateway("/chat")
        class ChatGateway:
            @SubscribeMessage("echo")
            @UsePipes(TrimPipe())
            async def on_echo(
                self, session: WebSocketSession, data: object
            ) -> dict[str, object]:
                session.join("lobby")
                return {"echo": data, "rooms": sorted(session.rooms)}

        # Also test WebSocketRoomManager broadcast directly
        sent_a: list[dict[str, object]] = []
        sent_b: list[dict[str, object]] = []

        async def recv() -> dict[str, object]:
            return {"type": "websocket.disconnect"}

        async def send_a(msg: dict[str, object]) -> None:
            sent_a.append(msg)

        async def send_b(msg: dict[str, object]) -> None:
            sent_b.append(msg)

        manager = WebSocketRoomManager()
        sess_a = WebSocketSession({}, recv, send_a, room_manager=manager)
        sess_b = WebSocketSession({}, recv, send_b, room_manager=manager)
        sess_a.join("room1")
        sess_b.join("room1")
        count = await sess_a.broadcast("room1", {"hello": "room"})
        self.assertEqual(count, 1)
        self.assertEqual(len(sent_a), 0)
        self.assertEqual(len(sent_b), 1)
        manager.leave_all(sess_a)
        manager.leave_all(sess_b)

        @Module(controllers=[ChatGateway], providers=[WsGuard])
        class WsModule:
            pass

        adapter = ASGIAdapter(Application(WsModule))
        self.assertIsNotNone(adapter)

    def test_cli_repl_debug(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli_main(
                [
                    "--config",
                    "examples/modular_api/aether.config.json",
                    "repl",
                    "--debug",
                ]
            )
        self.assertEqual(code, 0)
        self.assertIn("AppModule", buf.getvalue())

    async def test_v04_error_and_ws_branches(self) -> None:
        # 1. FileInterceptor 413 + 415 + 400 branches
        @Controller("/files")
        class FilesController:
            @Post("/up")
            @UseInterceptors(
                FileInterceptor(
                    "doc",
                    max_bytes=5,
                    allowed_types=("text/plain",),
                    required=True,
                )
            )
            async def upload(self) -> dict[str, str]:
                return {"ok": "1"}

        @Module(controllers=[FilesController])
        class FilesModule:
            pass

        adapter = ASGIAdapter(Application(FilesModule))
        adapter.use(SecurityHeadersMiddleware())
        async with TestHttpClient(adapter) as client:
            boundary = "----B1"

            def mp(ct: str, body_text: str, *, include_file: bool = True) -> bytes:
                if not include_file:
                    return (
                        f"--{boundary}\r\n"
                        'Content-Disposition: form-data; name="note"\r\n\r\n'
                        "hi\r\n"
                        f"--{boundary}--\r\n"
                    ).encode()
                return (
                    f"--{boundary}\r\n"
                    'Content-Disposition: form-data; name="doc"; filename="a.txt"\r\n'
                    f"Content-Type: {ct}\r\n\r\n"
                    f"{body_text}\r\n"
                    f"--{boundary}--\r\n"
                ).encode()

            r400 = await client.post(
                "/files/up",
                body=mp("text/plain", "ok", include_file=False),
                headers={"content-type": f"multipart/form-data; boundary={boundary}"},
            )
            self.assertEqual(r400.status_code, 400)

            r413 = await client.post(
                "/files/up",
                body=mp("text/plain", "toolongbody"),
                headers={"content-type": f"multipart/form-data; boundary={boundary}"},
            )
            self.assertEqual(r413.status_code, 413)

            r415 = await client.post(
                "/files/up",
                body=mp("application/pdf", "ok"),
                headers={"content-type": f"multipart/form-data; boundary={boundary}"},
            )
            self.assertEqual(r415.status_code, 415)

        # 2. QueueService drain + unknown job dead-letter
        queue = QueueService(retry_delay=0.0)
        await queue.enqueue("q1", "unknown_job", {"x": 1}, max_attempts=1)
        drained = await queue.drain("q1")
        self.assertEqual(len(drained), 1)
        self.assertEqual(len(queue.dead_letters("q1")), 1)

        # 3. Live WebSocket ASGI dispatch with @UseGuards + @UsePipes
        class AllowWsGuard:
            def can_activate(self, session: WebSocketSession) -> bool:
                return session.scope.get("allow", True) is True

        @WebSocketGateway("/ws-chat")
        class LiveWsGateway:
            @SubscribeMessage("ping")
            @UsePipes(TrimPipe())
            async def on_ping(
                self, session: WebSocketSession, data: object
            ) -> dict[str, object]:
                session.join("room")
                return {"pong": data}

        @Module(controllers=[LiveWsGateway], providers=[AllowWsGuard])
        class LiveWsModule:
            pass

        ws_adapter = ASGIAdapter(Application(LiveWsModule))
        incoming_messages: list[dict[str, object]] = [
            {"type": "websocket.text", "text": '{"event":"ping","data":"  hi  "}'},
            {"type": "websocket.disconnect"},
        ]
        incoming = iter(incoming_messages)
        outgoing: list[dict[str, object]] = []

        async def ws_recv() -> dict[str, object]:
            return next(incoming)

        async def ws_send(msg: dict[str, object]) -> None:
            outgoing.append(msg)

        await ws_adapter(
            {"type": "websocket", "path": "/ws-chat"},
            ws_recv,
            ws_send,
        )
        self.assertTrue(any('"pong": "hi"' in str(m.get("text", "")) for m in outgoing))

        # 4. WS guard rejection + session.leave() + room members
        @WebSocketGateway("/ws-guarded")
        class GuardedWsGateway:
            @SubscribeMessage("secret")
            async def on_secret(
                self, session: WebSocketSession, data: object
            ) -> dict[str, object]:
                del session, data
                return {"ok": True}

        from aether_http import StreamingResponse, UseGuards

        UseGuards(AllowWsGuard)(GuardedWsGateway)

        @Module(controllers=[GuardedWsGateway], providers=[AllowWsGuard])
        class GuardedWsModule:
            pass

        g_adapter = ASGIAdapter(Application(GuardedWsModule))
        g_messages: list[dict[str, object]] = [
            {"type": "websocket.text", "text": '{"event":"secret","data":{}}'},
            {"type": "websocket.disconnect"},
        ]
        g_incoming = iter(g_messages)
        g_outgoing: list[dict[str, object]] = []

        async def g_recv() -> dict[str, object]:
            return next(g_incoming)

        async def g_send(msg: dict[str, object]) -> None:
            g_outgoing.append(msg)

        await g_adapter(
            {"type": "websocket", "path": "/ws-guarded", "allow": False},
            g_recv,
            g_send,
        )
        self.assertTrue(any("Forbidden" in str(m.get("text", "")) for m in g_outgoing))

        # 5. SecurityHeadersMiddleware + CSRFMiddleware on StreamingResponse
        sec_mw = SecurityHeadersMiddleware()
        csrf_mw = CSRFMiddleware()

        async def stream_next() -> StreamingResponse:
            async def chunks():
                yield b"chunk"

            return StreamingResponse(chunks())

        req = Request(
            scope={"method": "GET", "path": "/stream", "headers": []},
            body=b"",
        )
        streamed = await sec_mw.handle(req, lambda: csrf_mw.handle(req, stream_next))
        self.assertIsInstance(streamed, StreamingResponse)

        # 6. TcpServer lifecycle + error branch
        tcp_server = TcpServer(port=0)
        await tcp_server.on_application_bootstrap()
        tcp_client = TcpClientProxy(port=tcp_server.bound_port)
        with self.assertRaises(RuntimeError):
            await tcp_client.send("missing.pattern", {})
        await tcp_server.on_application_shutdown()

        # 7. ReplSession & MiddlewareRouteSpec
        spec = MiddlewareRouteSpec(path="/users", method="GET")
        self.assertTrue(spec.matches("/users/1", "GET"))
        self.assertFalse(spec.matches("/users/1", "POST"))

    async def test_unique_decorators_memoize_timeout_deprecated_idempotent_permissions(
        self,
    ) -> None:
        # 1. @Memoize & @Timeout
        with self.assertRaises(ValueError):
            Memoize(0)
        with self.assertRaises(ValueError):
            Timeout(0)

        calls = 0

        @Memoize(ttl_seconds=10.0)
        async def compute(x: int) -> int:
            nonlocal calls
            calls += 1
            return x * 2

        self.assertEqual(await compute(5), 10)
        self.assertEqual(await compute(5), 10)
        self.assertEqual(calls, 1)

        @Timeout(0.01)
        async def slow() -> str:
            await asyncio.sleep(0.1)
            return "late"

        with self.assertRaises(TimeoutError):
            await slow()

        # 2. @Deprecated, @Idempotent, @RequirePermissions + PermissionsGuard
        with self.assertRaises(ValueError):
            Idempotent(ttl_seconds=0)
        with self.assertRaises(ValueError):
            RequirePermissions("")

        charge_calls = 0

        class InjectPermsMiddleware:
            async def handle(
                self, request: Request, next_handler: NextMiddleware
            ) -> Response:
                perms = request.headers.get("x-perms", "")
                if perms:
                    request.state["permissions"] = perms.split(",")
                result = await next_handler()
                if isinstance(result, Response):
                    return result
                return Response(status_code=200)

        @Controller("/billing")
        class BillingController:
            @Deprecated(sunset="2027-01-01")
            @Get("/legacy")
            async def legacy(self) -> dict[str, str]:
                return {"legacy": "ok"}

            @Idempotent(ttl_seconds=60.0)
            @Post("/charge")
            async def charge(self) -> dict[str, int]:
                nonlocal charge_calls
                charge_calls += 1
                return {"charge_id": charge_calls}

            @RequirePermissions("billing:write")
            @UseGuards(PermissionsGuard)
            @Post("/refund")
            async def refund(self) -> dict[str, str]:
                return {"refunded": "true"}

        @Module(controllers=[BillingController], providers=[PermissionsGuard])
        class BillingModule:
            pass

        adapter = ASGIAdapter(Application(BillingModule))
        adapter.use(InjectPermsMiddleware())
        async with TestHttpClient(adapter) as client:
            dep_res = await client.get("/billing/legacy")
            self.assertEqual(dep_res.status_code, 200)
            self.assertEqual(dep_res.headers.get("deprecation"), "true")
            self.assertEqual(dep_res.headers.get("sunset"), "2027-01-01")

            doc = (await client.get("/openapi.json")).json()
            assert isinstance(doc, dict)
            paths = doc["paths"]
            assert isinstance(paths, dict)
            legacy_path = paths["/billing/legacy"]
            assert isinstance(legacy_path, dict)
            self.assertTrue(legacy_path["get"]["deprecated"])

            # Idempotency-Key replays cached response on duplicate POST
            c1 = await client.post("/billing/charge", headers={"idempotency-key": "k1"})
            c2 = await client.post("/billing/charge", headers={"idempotency-key": "k1"})
            c3 = await client.post("/billing/charge", headers={"idempotency-key": "k2"})
            self.assertEqual(c1.json(), {"charge_id": 1})
            self.assertEqual(c2.json(), {"charge_id": 1})
            self.assertEqual(c3.json(), {"charge_id": 2})

            # PermissionsGuard enforces @RequirePermissions
            r_deny = await client.post("/billing/refund")
            self.assertEqual(r_deny.status_code, 403)
            r_allow = await client.post(
                "/billing/refund", headers={"x-perms": "billing:read,billing:write"}
            )
            self.assertEqual(r_allow.status_code, 201)
