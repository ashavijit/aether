# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

from aether import (
    Application,
    ApplicationStateError,
    ContainerClosedError,
    DuplicateProviderError,
    Injectable,
    Module,
    ModuleVisibilityError,
    Provider,
    Scope,
    ScopeError,
)
from aether_cli import main as cli_main
from aether_cli.commands.lock import check_lock, write_lock
from aether_config import ProjectConfig, Settings
from aether_http import ASGIAdapter, Controller, Get, Request, StreamingResponse
from aether_jobs import Cron, Interval, SchedulerService
from aether_redis import InMemoryCacheStore, RedisConfig
from aether_testing import TestApplication, TestHttpClient


@dataclass(frozen=True, slots=True)
class _TypedCfg(Settings):
    port: int = 8000
    rate: float = 1.0
    flag: bool = False
    opt: int | str = 1


class BranchCoverageExtraTests(unittest.IsolatedAsyncioTestCase):
    """Additional branch coverage tests for lock, settings, DI, core, jobs, and ASGI."""

    def test_lock_and_prod_error_branches(self) -> None:
        """Exercise check_lock, write_lock, and run_prod error paths."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            cfg_path = root / "aether.config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "_copyright": "Copyright (c) 2026 Aether contributors.",
                        "_version": "0.1.0",
                        "application": "examples.modular_api.main:app",
                        "environment": "production",
                        "server": {"host": "127.0.0.1", "port": 8000, "workers": 1},
                    }
                ),
                encoding="utf-8",
            )
            cfg = ProjectConfig.load(file=cfg_path, env_prefix="AETHER")

            # Missing lock
            with self.assertRaises(ValueError):
                check_lock(cfg_path, cfg)

            lock_path = root / "aether.lock"
            lock_path.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                check_lock(cfg_path, cfg)

            uv_lock = root / "uv.lock"
            uv_lock.write_text(
                'requires-python = ">=3.12"\n\n[[package]]\nname = "a"\n'
                'version = "1.0.0"\n'
                'source = { registry = "https://pypi.org/simple" }\n'
                '[package.sdist]\nhash = "sha256:' + "a" * 64 + '"\n',
                encoding="utf-8",
            )
            write_lock(cfg_path)
            valid_lock = json.loads(lock_path.read_text(encoding="utf-8"))

            for mutator in (
                lambda d: d.update({"format_version": 2}),
                lambda d: d["project"].update({"config_file": "other.json"}),
                lambda d: d["project"].update({"application": "x:y"}),
                lambda d: d.update({"python": {}}),
                lambda d: d.update({"resolver": {"name": "pip"}}),
                lambda d: d.update({"_version": "9.9.9"}),
                lambda d: d["resolver"].update({"lockfile": "other.lock"}),
                lambda d: d["resolver"].update(
                    {"lockfile_sha256": "sha256:" + "0" * 64}
                ),
                lambda d: d.update({"packages": []}),
                lambda d: d.update({"packages": [{"name": "a", "version": "bad!"}]}),
                lambda d: d.update(
                    {
                        "packages": [
                            {
                                "name": "a",
                                "version": "1.0.0",
                                "source": {"type": "registry"},
                                "hashes": [],
                            }
                        ]
                    }
                ),
                lambda d: d.update(
                    {
                        "packages": [
                            {
                                "name": "a",
                                "version": "1.0.0",
                                "source": {
                                    "type": "registry",
                                    "url": "https://pypi.org",
                                },
                                "hashes": ["badhash"],
                            }
                        ]
                    }
                ),
            ):
                broken = json.loads(json.dumps(valid_lock))
                mutator(broken)
                lock_path.write_text(json.dumps(broken), encoding="utf-8")
                with self.assertRaises(ValueError):
                    check_lock(cfg_path, cfg)

            # prod without --app on fresh dir
            fresh_cfg = root / "fresh" / "aether.config.json"
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli_main(["--config", str(fresh_cfg), "prod"]), 1)

    def test_settings_and_provider_error_branches(self) -> None:
        """Exercise Settings parsing errors and Provider validation."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            p = Path(tmp_dir) / "s.json"
            with self.assertRaises(ValueError):
                _TypedCfg.load(file=p, env_prefix="APP")
            p.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                _TypedCfg.load(file=p, env_prefix="APP")
            p.write_text('{"port": "bad"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                _TypedCfg.load(file=p, env_prefix="APP", environ={})
            p.write_text('{"rate": "bad"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                _TypedCfg.load(file=p, env_prefix="APP", environ={})
            p.write_text('{"opt": []}', encoding="utf-8")
            with self.assertRaises(ValueError):
                _TypedCfg.load(file=p, env_prefix="APP", environ={})

        with self.assertRaises(ValueError):
            Provider(provide=int)
        with self.assertRaises(TypeError):
            Provider(provide=[], use_value=1)

    async def test_application_container_cache_jobs_and_asgi_branches(self) -> None:
        """Exercise Application state, Redis TTL, Jobs cron, and ASGI errors."""

        @Injectable(scope=Scope.REQUEST)
        class _ReqOnly:
            pass

        @Injectable()
        class _BadShutdown:
            async def on_application_shutdown(self) -> None:
                raise RuntimeError("shutdown boom")

        @Controller("/docs")
        class _ConflictCtrl:
            @Get("/")
            async def idx(self) -> str:
                return "ok"

        @Module(controllers=[_ConflictCtrl])
        class _ConflictMod:
            pass

        @Module(providers=[_ReqOnly, _BadShutdown])
        class _SimpleMod:
            pass

        app = Application.create(_SimpleMod)
        await app.start()
        with self.assertRaises(ApplicationStateError):
            await app.start()
        with self.assertRaises(ScopeError):
            await app.resolve(_ReqOnly)
        with self.assertRaises(ExceptionGroup):
            await app.close()
        await app.close()
        with self.assertRaises(ContainerClosedError):
            await app.container.resolve(_BadShutdown)

        # ASGI errors
        with self.assertRaises(ValueError):
            ASGIAdapter(
                Application.create(_SimpleMod), docs_url="/docs", openapi_url=None
            )

        conflict_adapter = ASGIAdapter(Application.create(_ConflictMod))
        with self.assertRaises(RuntimeError):
            async with TestHttpClient(conflict_adapter):
                pass

        # Redis TTL + delete + clear
        cache = InMemoryCacheStore(RedisConfig())
        await cache.set("k1", "v1", ttl_seconds=0.001)
        await asyncio.sleep(0.01)
        self.assertIsNone(await cache.get("k1"))
        await cache.set("k2", "v2")
        self.assertEqual(await cache.get("k2"), "v2")
        await cache.delete("k2")
        await cache.clear()
        await cache.close()

        # Jobs error branches
        sched = SchedulerService()
        with self.assertRaises(ValueError):
            Interval(0)
        with self.assertRaises(ValueError):
            Cron("* * *")
        with self.assertRaises(ValueError):
            Cron("*/0 * * * *")
        with self.assertRaises(ValueError):
            Cron("99 * * * *")
        with self.assertRaises(ValueError):
            sched.add_interval("bad", 0, lambda: None)

        # StreamingResponse HEAD
        @Controller("/streamhead")
        class _StreamHeadCtrl:
            @Get("/")
            async def s(self) -> StreamingResponse:
                async def _gen():  # type: ignore[no-untyped-def]
                    yield b"abc"

                return StreamingResponse(_gen())

        @Module(controllers=[_StreamHeadCtrl])
        class _StreamMod:
            pass

        async with TestApplication(_StreamMod) as ta:
            c = ta.create_http_client()
            res = await c.head("/streamhead")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.body, b"")

    async def test_cli_generators_prod_install_and_di_aliases(self) -> None:
        """Exercise CLI generators, prod update, install errors, and DI aliases."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            cfg_path = root / "aether.config.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "_version": "0.1.0",
                        "application": "demo_pkg.main:app",
                        "environment": "development",
                    }
                ),
                encoding="utf-8",
            )
            for kind in (
                "module",
                "controller",
                "service",
                "middleware",
                "interceptor",
                "filter",
            ):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(
                        cli_main(["--config", str(cfg_path), "g", kind, "demo"]), 0
                    )
            # Duplicate file error
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    cli_main(["--config", str(cfg_path), "g", "module", "demo"]), 1
                )
            # Invalid identifier
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    cli_main(["--config", str(cfg_path), "g", "module", "123bad"]), 1
                )

            # prod updating existing config with mocked uv lock
            (root / "uv.lock").write_text(
                'requires-python = ">=3.12"\n\n[[package]]\nname = "a"\n'
                'version = "1.0.0"\n'
                'source = { registry = "https://pypi.org/simple" }\n'
                '[package.sdist]\nhash = "sha256:' + "b" * 64 + '"\n',
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli_main(["--config", str(cfg_path), "prod"]), 0)
            with patch("aether_cli.commands.install.shutil.which", return_value=None):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        cli_main(["--config", str(cfg_path), "install"]), 1
                    )
                with patch("aether_cli.commands.install.subprocess.run") as run_pip:
                    run_pip.return_value.returncode = 0
                    self.assertEqual(
                        cli_main(["--config", str(cfg_path), "install", "--from-lock"]),
                        0,
                    )

        # DI async factory, alias, and transient close
        closed: list[str] = []

        class _Closable:
            async def aclose(self) -> None:
                closed.append("aclose")

        async def _make_closable() -> _Closable:
            return _Closable()

        @Module(
            providers=[
                Provider(provide=_Closable, use_factory=_make_closable),
                Provider(provide="alias_closable", use_existing=_Closable),
            ],
            exports=[_Closable, "alias_closable"],
        )
        class _AliasMod:
            pass

        async with TestApplication(_AliasMod) as ta:
            obj = await ta.resolve("alias_closable")
            self.assertIsInstance(obj, _Closable)
        self.assertEqual(closed, ["aclose"])

    async def test_routing_di_and_asgi_error_branches(self) -> None:
        """Exercise routing validation, DI visibility, and ASGI 400/500 paths."""

        class _Private:
            pass

        @Module(providers=[_Private])
        class _PrivateMod:
            pass

        @Module(
            imports=[_PrivateMod],
            providers=[
                Provider(
                    provide="needs_private",
                    use_factory=lambda p: p,
                    inject=[_Private],
                )
            ],
        )
        class _BadVisibilityMod:
            pass

        with self.assertRaises(ModuleVisibilityError):
            app = Application.create(_BadVisibilityMod)
            await app.start()

        @Module(providers=[_Private, _Private])
        class _DupMod:
            pass

        with self.assertRaises(DuplicateProviderError):
            app2 = Application.create(_DupMod)
            await app2.start()

        # Routing validation errors
        class _NoDec:
            pass

        @Module(controllers=[_NoDec])
        class _NoDecMod:
            pass

        with self.assertRaises(ValueError):
            from aether_http.routing import Router

            Router.from_modules([_NoDecMod])

        @Controller("/dup")
        class _DupRouteCtrl:
            @Get("/a")
            async def a1(self) -> str:
                return "1"

            @Get("/a")
            async def a2(self) -> str:
                return "2"

        @Module(controllers=[_DupRouteCtrl])
        class _DupRouteMod:
            pass

        with self.assertRaises(ValueError):
            from aether_http.routing import Router

            Router.from_modules([_DupRouteMod])

        # ASGI 500 unhandled exception & Request.url
        @Controller("/err")
        class _ErrCtrl:
            @Get("/crash")
            async def crash(self) -> str:
                raise RuntimeError("unhandled")

            @Get("/echo")
            async def echo(self, req: Request) -> dict[str, str]:
                return {"url": req.url}

        @Module(controllers=[_ErrCtrl])
        class _ErrMod:
            pass

        async with TestApplication(_ErrMod) as ta:
            client = ta.create_http_client()
            res500 = await client.get("/err/crash")
            self.assertEqual(res500.status_code, 500)
            res_url = await client.get("/err/echo", query={"a": "1"})
            self.assertEqual(res_url.status_code, 200)
            self.assertEqual(res_url.json(), {"url": "/err/echo?a=1"})

    async def test_ws_session_prod_uv_and_http_client_methods(self) -> None:
        """Exercise WebSocket on_connect, TestHttpClient verbs, and prod uv.lock."""
        from aether_http import SubscribeMessage, WebSocketGateway, WebSocketSession

        @WebSocketGateway("/ws/life")
        class _LifeGateway:
            async def on_connect(self, session: WebSocketSession) -> None:
                await session.accept(subprotocol="json")

            @SubscribeMessage("hi")
            async def on_hi(self, session: WebSocketSession, data: object) -> None:
                await session.send_json({"ok": data})

        @Controller("/verbs")
        class _VerbsCtrl:
            @Get("/bytes")
            async def get_bytes(self) -> bytes:
                return b"raw-bytes"

        @Module(controllers=[_LifeGateway, _VerbsCtrl])
        class _VerbsMod:
            pass

        async with TestApplication(_VerbsMod) as ta:
            client = ta.create_http_client()
            raw = await client.get("/verbs/bytes")
            self.assertEqual(raw.status_code, 200)
            self.assertEqual(raw.body, b"raw-bytes")

            self.assertEqual(
                (await client.put("/verbs/bytes", body="x")).status_code, 405
            )
            self.assertEqual(
                (await client.patch("/verbs/bytes", body=b"x")).status_code, 405
            )
            self.assertEqual((await client.delete("/verbs/bytes")).status_code, 405)

            async with client.websocket("/ws/life") as ws:
                await ws.send_json({"event": "hi", "data": 42})
                msg = await ws.receive_json()
                self.assertEqual(msg, {"ok": 42})

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            cfg_path = root / "aether.config.json"
            cfg_path.write_text("[", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(
                    cli_main(["--config", str(cfg_path), "prod", "--app", "a:b"]), 1
                )
            cfg_path.unlink()
            with patch(
                "aether_cli.commands.prod.shutil.which", return_value="/usr/bin/uv"
            ):
                with patch("aether_cli.commands.prod.subprocess.run") as run_uv:
                    run_uv.return_value.returncode = 1
                    self.assertEqual(
                        cli_main(["--config", str(cfg_path), "prod", "--app", "a:b"]),
                        1,
                    )

    async def test_responses_pipes_app_and_test_app_edges(self) -> None:
        """Exercise JSONResponse serialization, ValidationPipe, and App state."""
        from enum import StrEnum

        from aether_http import (
            ArgumentMetadata,
            JSONResponse,
            RequestValidationError,
            ValidationPipe,
        )

        class _Kind(StrEnum):
            A = "a"

        class _Dumpable:
            def model_dump(self) -> dict[str, str]:
                return {"k": "v"}

        self.assertEqual(JSONResponse(_Kind.A).body, b'"a"')
        self.assertEqual(JSONResponse(_Dumpable()).body, b'{"k": "v"}')
        with self.assertRaises(TypeError):
            JSONResponse(object())

        vp = ValidationPipe()
        self.assertIsNone(
            vp.transform(None, ArgumentMetadata(type="query", metatype=str | None))
        )
        with self.assertRaises(RequestValidationError):
            vp.transform(None, ArgumentMetadata(type="query", metatype=str))
        with self.assertRaises(RequestValidationError):
            vp.transform(True, ArgumentMetadata(type="query", metatype=float))
        self.assertEqual(
            vp.transform("3.5", ArgumentMetadata(type="query", metatype=float)), 3.5
        )
        self.assertEqual(
            vp.transform({"x": "1"}, ArgumentMetadata(type="body", metatype=dict)),
            {"x": "1"},
        )

        @Module()
        class _EmptyMod:
            pass

        unstarted = Application.create(_EmptyMod)
        with self.assertRaises(ApplicationStateError):
            _ = unstarted.graph
        with self.assertRaises(ApplicationStateError):
            _ = unstarted.container
        with self.assertRaises(ApplicationStateError):
            await unstarted.resolve(int)

        async with TestApplication(_EmptyMod) as ta:
            with self.assertRaises(RuntimeError):
                await ta.__aenter__()
