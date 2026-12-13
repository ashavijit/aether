# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from unittest.mock import patch

from aether import (
    Global,
    Module,
    ModuleDefinitionError,
    Reflector,
    SetMetadata,
)
from aether_cli import main as cli_main
from aether_config import Settings
from aether_http import (
    ArgumentMetadata,
    ASGIAdapter,
    BadRequestException,
    ConflictException,
    Controller,
    DefaultValuePipe,
    ForbiddenException,
    Get,
    HealthCheckService,
    InternalServerErrorException,
    OpenAPIConfig,
    ParseBoolPipe,
    ParseIntPipe,
    RequestValidationError,
    StaticFilesMiddleware,
    SubscribeMessage,
    TextResponse,
    UnauthorizedException,
    ValidationPipe,
    WebSocketGateway,
    WebSocketSession,
)
from aether_http.openapi import OpenAPIGenerator
from aether_http.routing import Router
from aether_testing import TestApplication, TestHttpClient


class _Color(StrEnum):
    RED = "red"
    BLUE = "blue"


@dataclass(frozen=True, slots=True)
class _ComplexSettings(Settings):
    enabled: bool = True
    ratio: float = 1.5
    count: int = 3
    note: str | None = None


@dataclass(frozen=True, slots=True)
class _NestedDto:
    color: _Color
    tags: list[int]
    meta: dict[str, str]
    ratio: float
    note: str | None = None


class _SchemaModel:
    @classmethod
    def model_json_schema(cls) -> dict[str, object]:
        return {"type": "object", "properties": {"id": {"type": "integer"}}}


@Controller("/cov")
class _CovController:
    @Get("/text")
    async def text_route(self) -> object:
        return TextResponse("hello")

    @Get("/schema")
    async def schema_route(self) -> _SchemaModel:
        return _SchemaModel()

    @Get("/bad")
    async def bad(self) -> None:
        raise BadRequestException()

    @Get("/unauth")
    async def unauth(self) -> None:
        raise UnauthorizedException()

    @Get("/forbid")
    async def forbid(self) -> None:
        raise ForbiddenException()

    @Get("/conflict")
    async def conflict(self) -> None:
        raise ConflictException()

    @Get("/ise")
    async def ise(self) -> None:
        raise InternalServerErrorException()


@WebSocketGateway("/ws/cov")
class _CovGateway:
    @SubscribeMessage("echo")
    async def on_echo(self, session: WebSocketSession, data: object) -> object:
        return {"echo": data}


@Module(controllers=[_CovController, _CovGateway])
class _CovModule:
    pass


class BranchCoverageTests(unittest.IsolatedAsyncioTestCase):
    """Focused branch coverage tests across CLI, config, core, HTTP, and testing."""

    async def test_static_files_health_503_exceptions_and_openapi(self) -> None:
        """Exercise StaticFilesMiddleware, failing HealthCheck, exceptions, OpenAPI."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            static_dir = Path(tmp_dir)
            (static_dir / "hello.txt").write_text("world", encoding="utf-8")

            async with TestApplication(_CovModule) as test_app:
                adapter = ASGIAdapter(test_app.application)
                adapter.use(StaticFilesMiddleware(static_dir, prefix="/static"))
                client = TestHttpClient(adapter)

                hit = await client.get("/static/hello.txt")
                self.assertEqual(hit.status_code, 200)
                self.assertEqual(hit.body, b"world")

                miss = await client.get("/static/missing.txt")
                self.assertEqual(miss.status_code, 404)

                traversal = await client.get("/static/../secret.txt")
                self.assertEqual(traversal.status_code, 404)

                text_res = await client.get("/cov/text")
                self.assertEqual(text_res.status_code, 200)
                self.assertEqual(text_res.text, "hello")

                for path, code in (
                    ("/cov/bad", 400),
                    ("/cov/unauth", 401),
                    ("/cov/forbid", 403),
                    ("/cov/conflict", 409),
                    ("/cov/ise", 500),
                ):
                    res = await client.get(path)
                    self.assertEqual(res.status_code, code)

                router = Router.from_application(test_app.application)
                doc = OpenAPIGenerator(
                    router.routes, OpenAPIConfig(title="Cov", version="1.0")
                ).document()
                self.assertIn("paths", doc)
                gen = OpenAPIGenerator((), OpenAPIConfig(title="T", version="1.0"))
                self.assertEqual(gen.schema(_Color)["type"], "string")
                self.assertEqual(gen.schema(dict[str, int])["type"], "object")
                self.assertIn("anyOf", gen.schema(int | str))
                self.assertEqual(gen.schema(_SchemaModel)["type"], "object")

                class _DownIndicator:
                    name = "cache"

                    def check(self) -> dict[str, object]:
                        return {"status": "down"}

                class _CrashIndicator:
                    name = "db"

                    def check(self) -> dict[str, object]:
                        raise RuntimeError("boom")

                hc = HealthCheckService([_DownIndicator(), _CrashIndicator()])
                hc_res = await hc.check()
                self.assertEqual(hc_res.status_code, 503)

                # Unknown WS path -> close 4404
                with self.assertRaises(RuntimeError):
                    async with client.websocket("/ws/unknown"):
                        pass

                # Invalid JSON frame on WS -> error frame
                async with client.websocket("/ws/cov") as ws:
                    await ws._in_queue.put(
                        {"type": "websocket.receive", "text": "{bad"}
                    )
                    err = await ws.receive_json()
                    self.assertEqual(err, {"error": "Invalid JSON frame"})

    def test_cli_info_server_validation_and_lock_errors(self) -> None:
        """Exercise aether info, dev/start, config-check errors, and lock errors."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli_main(["info"]), 0)
        self.assertIn("Aether CLI:", out.getvalue())

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            cfg_path = root / "aether.config.json"

            # Inspect modules & providers
            cfg_path.write_text(
                json.dumps(
                    {
                        "_copyright": "Copyright (c) 2026 Aether contributors.",
                        "_version": "0.1.0",
                        "application": "examples.modular_api.main:app",
                    }
                ),
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    cli_main(["--config", str(cfg_path), "inspect", "modules"]), 0
                )
                self.assertEqual(
                    cli_main(["--config", str(cfg_path), "inspect", "providers"]), 0
                )

            # Mock uvicorn for dev and start
            with patch("importlib.util.find_spec", return_value=object()):
                with patch("subprocess.run") as run_mock:
                    run_mock.return_value.returncode = 0
                    self.assertEqual(cli_main(["--config", str(cfg_path), "dev"]), 0)
            with patch("importlib.util.find_spec", return_value=None):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(cli_main(["--config", str(cfg_path), "dev"]), 1)

            # Invalid config cases
            for bad_cfg in (
                {"_version": "9.9.9", "application": "a:b"},
                {"_version": "0.1.0", "application": "a:b", "server": {"port": 0}},
                {"_version": "0.1.0", "application": "a:b", "server": {"workers": 0}},
                {"_version": "0.1.0", "application": "a:b", "environment": "bad"},
                {"_version": "0.1.0", "application": "no_colon"},
                {"_version": "0.1.0", "application": "a:b", "server": {"host": ""}},
            ):
                cfg_path.write_text(json.dumps(bad_cfg), encoding="utf-8")
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(
                        cli_main(["--config", str(cfg_path), "config-check"]), 1
                    )

            # Missing uv.lock on lock
            cfg_path.write_text(
                json.dumps(
                    {
                        "_version": "0.1.0",
                        "application": "examples.modular_api.main:app",
                    }
                ),
                encoding="utf-8",
            )
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli_main(["--config", str(cfg_path), "lock"]), 1)

    def test_settings_pipes_reflector_and_test_app_errors(self) -> None:
        """Exercise Settings conversions, Pipe errors, Reflector, and TestApp guards."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            s_path = Path(tmp_dir) / "settings.json"
            s_path.write_text('{"enabled": "false", "ratio": "2.5"}', encoding="utf-8")
            loaded = _ComplexSettings.load(
                file=s_path,
                env_prefix="APP",
                environ={"APP__COUNT": "7", "APP__NOTE": "hi"},
            )
            self.assertFalse(loaded.enabled)
            self.assertEqual(loaded.ratio, 2.5)
            self.assertEqual(loaded.count, 7)
            self.assertEqual(loaded.note, "hi")

            s_path.write_text('{"enabled": "yes"}', encoding="utf-8")
            self.assertTrue(
                _ComplexSettings.load(file=s_path, env_prefix="APP", environ={}).enabled
            )

            with self.assertRaises(TypeError):
                Settings.load(file=s_path, env_prefix="APP")
            with self.assertRaises(ValueError):
                _ComplexSettings.load(
                    file=s_path,
                    env_prefix="APP",
                    environ={"APP__1INVALID": "x"},
                )

        # Pipes
        meta_bool = ArgumentMetadata(type="query", metatype=bool, data="flag")
        self.assertTrue(ParseBoolPipe().transform("true", meta_bool))
        self.assertFalse(ParseBoolPipe().transform("off", meta_bool))
        with self.assertRaises(RequestValidationError):
            ParseBoolPipe().transform("maybe", meta_bool)

        meta_int = ArgumentMetadata(type="param", metatype=int, data="id")
        with self.assertRaises(RequestValidationError):
            ParseIntPipe().transform(True, meta_int)

        dv = DefaultValuePipe("fallback")
        self.assertEqual(dv.transform(None, meta_bool), "fallback")
        self.assertEqual(dv.transform("val", meta_bool), "val")

        vp = ValidationPipe()
        dto = vp.transform(
            {"color": "red", "tags": ["1", "2"], "meta": {"a": "b"}, "ratio": "1.2"},
            ArgumentMetadata(type="body", metatype=_NestedDto, data="dto"),
        )
        self.assertIsInstance(dto, _NestedDto)
        with self.assertRaises(RequestValidationError):
            vp.transform(
                {"color": "red", "unknown": 1},
                ArgumentMetadata(type="body", metatype=_NestedDto, data="dto"),
            )

        # Reflector & Global error
        @SetMetadata("tags", ["a"])
        class _Dummy:
            pass

        @SetMetadata("tags", ["b"])
        def _fn() -> None:
            pass

        ref = Reflector()
        self.assertEqual(ref.get("missing", _Dummy, "def"), "def")
        self.assertEqual(ref.get_all_and_merge("tags", [_Dummy, _fn]), ["a", "b"])
        with self.assertRaises(ModuleDefinitionError):
            Global()("not_a_class")  # type: ignore[arg-type]

        # TestApplication pre-entry errors
        ta = TestApplication(_CovModule)
        with self.assertRaises(RuntimeError):
            _ = ta.application
        self.assertIs(ta.override_value(int, 1), ta)
        with self.assertRaises(ValueError):
            from aether import Provider

            ta.override(int, Provider(provide=str, use_value="x"))
