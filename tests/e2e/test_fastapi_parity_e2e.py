# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

import sys
import tempfile
import types
import unittest
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from aether import Injectable, Module
from aether_database import (
    DatabaseAdapter,
    DatabaseConfig,
    DatabaseModule,
    PostgresDatabase,
    SqliteDatabase,
)
from aether_http import (
    ApiOAuth2,
    BackgroundTasks,
    Body,
    Controller,
    Cookies,
    Depends,
    Field,
    FileResponse,
    Get,
    Header,
    OAuth2AuthorizationCodeBearer,
    OAuth2PasswordBearer,
    Param,
    Post,
    Query,
    Request,
    Response,
    StaticFilesMiddleware,
    StreamingResponse,
    filter_response_model,
    negotiate_media_type,
    negotiate_response,
)
from aether_redis import (
    InMemoryCacheStore,
    RedisAsyncioQueueClient,
    RedisCacheStore,
    RedisConfig,
    RedisModule,
)
from aether_testing import TestApplication

_OAUTH2_PWD = OAuth2PasswordBearer(
    "/auth/token", scopes={"read": "Read items", "write": "Write items"}
)
_OAUTH2_CODE = OAuth2AuthorizationCodeBearer(
    "https://auth.example.com/authorize",
    "https://auth.example.com/token",
    scopes={"openid": "OIDC"},
)

_DEP_EVENTS: list[str] = []
_DEP_COUNTER = {"calls": 0}


def _get_prefix(q: Annotated[str, Query()] = "hi") -> str:
    _DEP_COUNTER["calls"] += 1
    return q.upper()


def _sync_session() -> Iterator[str]:
    _DEP_EVENTS.append("sync:enter")
    try:
        yield "sync-db"
    finally:
        _DEP_EVENTS.append("sync:exit")


async def _async_session(
    prefix: Annotated[str, Depends(_get_prefix)],
    cached_prefix: Annotated[str, Depends(_get_prefix)],
) -> AsyncIterator[str]:
    _DEP_EVENTS.append(f"async:enter:{prefix}:{cached_prefix}")
    try:
        yield f"async-db:{prefix}"
    finally:
        _DEP_EVENTS.append("async:exit")


@Injectable()
class _HelperSvc:
    def tag(self) -> str:
        return "svc"


def _extract_all(
    svc: _HelperSvc,
    item_id: Annotated[str, Param()],
    x_trace: Annotated[str, Header()] = "t1",
    sess: Annotated[str, Cookies()] = "c1",
) -> str:
    return f"{svc.tag()}:{item_id}:{x_trace}:{sess}"


class _PaginationDep:
    def __init__(
        self, page: Annotated[int, Query()], size: Annotated[int, Query()] = 10
    ) -> None:
        self.page = page
        self.size = size


@dataclass(frozen=True, slots=True)
class _CatDto:
    meows: int


@dataclass(frozen=True, slots=True)
class _DogDto:
    barks: int


@dataclass(frozen=True, slots=True)
class _CreateItemDto:
    name: Annotated[str, Field(min_length=3, max_length=20, pattern=r"^[a-z0-9-]+$")]
    price: Annotated[float, Field(gt=0, le=1000)]
    tier: Literal["free", "pro"] = "free"


@dataclass(frozen=True, slots=True)
class _PublicUserDto:
    id: int
    name: str


class FastAPIParityE2ETests(unittest.IsolatedAsyncioTestCase):
    async def test_field_constraints_detailed_422_response_model_and_openapi(
        self,
    ) -> None:
        @Controller("/items")
        class ItemsController:
            @Post("/", response_model=_PublicUserDto)
            async def create(
                self, dto: Annotated[_CreateItemDto, Body()]
            ) -> dict[str, object]:
                return {
                    "id": 7,
                    "name": dto.name,
                    "secret_hash": "must-be-stripped",
                }

            @Get("/list", response_model=list[_PublicUserDto])
            async def list_items(
                self, limit: Annotated[int, Query(), Field(ge=1, le=50)] = 10
            ) -> list[dict[str, object]]:
                return [{"id": limit, "name": "ok", "internal": True}]

        @Module(controllers=[ItemsController])
        class AppModule:
            pass

        async with TestApplication(AppModule) as app:
            client = app.create_http_client(openapi_url="/openapi.json")

            ok = await client.post(
                "/items/", json={"name": "widget-1", "price": 19.5, "tier": "pro"}
            )
            self.assertEqual(ok.status_code, 201)
            self.assertEqual(ok.json(), {"id": 7, "name": "widget-1"})

            listed = await client.get("/items/list", query={"limit": "5"})
            self.assertEqual(listed.status_code, 200)
            self.assertEqual(listed.json(), [{"id": 5, "name": "ok"}])

            bad = await client.post(
                "/items/", json={"name": "x", "price": 0, "tier": "pro"}
            )
            self.assertEqual(bad.status_code, 422)
            bad_body = bad.json()
            assert isinstance(bad_body, dict)
            self.assertIn("errors", bad_body)
            self.assertEqual(bad_body["errors"][0]["type"], "too_short")

            bad_query = await client.get("/items/list", query={"limit": "99"})
            self.assertEqual(bad_query.status_code, 422)

            spec_res = await client.get("/openapi.json")
            spec = spec_res.json()
            assert isinstance(spec, dict)
            dto_schema = spec["components"]["schemas"]["_CreateItemDto"]
            self.assertEqual(dto_schema["properties"]["name"]["minLength"], 3)
            self.assertEqual(dto_schema["properties"]["price"]["exclusiveMinimum"], 0)
            self.assertEqual(dto_schema["properties"]["tier"]["enum"], ["free", "pro"])

    async def test_depends_with_sync_async_yield_and_background_tasks(self) -> None:
        _DEP_EVENTS.clear()
        _DEP_COUNTER["calls"] = 0

        async def record_bg(label: str) -> None:
            _DEP_EVENTS.append(f"bg:{label}")

        @Controller("/deps")
        class DepsController:
            @Get("/")
            async def handle(
                self,
                bg: BackgroundTasks,
                session: Annotated[str, Depends(_async_session)],
                sync_db: object = Depends(_sync_session),
            ) -> dict[str, object]:
                bg.add_task(record_bg, "done")
                _DEP_EVENTS.append("handler")
                return {"session": session, "sync": sync_db}

        @Module(controllers=[DepsController])
        class AppModule:
            pass

        async with TestApplication(AppModule) as app:
            client = app.create_http_client()
            res = await client.get("/deps/", query={"q": "yo"})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json(), {"session": "async-db:YO", "sync": "sync-db"})

        self.assertEqual(_DEP_COUNTER["calls"], 1)
        self.assertEqual(
            _DEP_EVENTS,
            [
                "async:enter:YO:YO",
                "sync:enter",
                "handler",
                "sync:exit",
                "async:exit",
                "bg:done",
            ],
        )

    async def test_oauth2_openapi_schemes_and_token_extraction(self) -> None:
        @Controller("/oauth")
        class OAuthController:
            @Get("/me")
            async def me(
                self, token: Annotated[str, Depends(_OAUTH2_PWD)]
            ) -> dict[str, str]:
                return {"token": token}

            @Get("/sso")
            @ApiOAuth2(
                "OAuth2AuthorizationCodeBearer",
                token_url="https://auth.example.com/token",
                authorization_url="https://auth.example.com/authorize",
                scopes={"openid": "OIDC"},
                required_scopes=("openid",),
            )
            async def sso(
                self, token: Annotated[str | None, Depends(_OAUTH2_CODE)]
            ) -> dict[str, object]:
                return {"token": token}

        @Module(controllers=[OAuthController])
        class AppModule:
            pass

        async with TestApplication(AppModule) as app:
            client = app.create_http_client(openapi_url="/openapi.json")
            unauth = await client.get("/oauth/me")
            self.assertEqual(unauth.status_code, 401)

            auth = await client.get(
                "/oauth/me", headers={"authorization": "Bearer tok-123"}
            )
            self.assertEqual(auth.status_code, 200)
            self.assertEqual(auth.json(), {"token": "tok-123"})

            spec = (await client.get("/openapi.json")).json()
            assert isinstance(spec, dict)
            schemes = spec["components"]["securitySchemes"]
            self.assertEqual(schemes["OAuth2PasswordBearer"]["type"], "oauth2")
            self.assertIn("password", schemes["OAuth2PasswordBearer"]["flows"])
            self.assertIn(
                "authorizationCode", schemes["OAuth2AuthorizationCodeBearer"]["flows"]
            )
            self.assertEqual(
                spec["paths"]["/oauth/sso"]["get"]["security"],
                [{"OAuth2AuthorizationCodeBearer": ["openid"]}],
            )

    async def test_range_206_static_files_and_content_negotiation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            sample = Path(tmp_dir) / "hello.txt"
            sample.write_bytes(b"0123456789")

            partial = FileResponse(sample, range_header="bytes=2-5")
            self.assertEqual(partial.status_code, 206)
            self.assertEqual(partial.body, b"2345")
            self.assertIn((b"content-range", b"bytes 2-5/10"), partial.headers)

            suffix = FileResponse(sample, range_header="bytes=-3")
            self.assertEqual(suffix.status_code, 206)
            self.assertEqual(suffix.body, b"789")

            invalid = FileResponse(sample, range_header="bytes=99-120")
            self.assertEqual(invalid.status_code, 416)
            self.assertIn((b"content-range", b"bytes */10"), invalid.headers)

            @Controller("/neg")
            class NegController:
                @Get("/")
                async def get_neg(self, request: Request) -> Response:
                    return negotiate_response(
                        request.headers.get("accept"), {"ok": True, "n": 1}
                    )

            @Module(controllers=[NegController])
            class AppModule:
                pass

            async with TestApplication(AppModule) as app:
                adapter = app.application
                from aether_http import ASGIAdapter
                from aether_testing import TestHttpClient

                asgi = ASGIAdapter(adapter)
                asgi.use(StaticFilesMiddleware(tmp_dir, prefix="/static"))
                async with TestHttpClient(asgi) as client:
                    static_range = await client.get(
                        "/static/hello.txt", headers={"range": "bytes=0-3"}
                    )
                    self.assertEqual(static_range.status_code, 206)
                    self.assertEqual(static_range.body, b"0123")

                    xml_res = await client.get(
                        "/neg/", headers={"accept": "application/xml"}
                    )
                    self.assertEqual(xml_res.status_code, 200)
                    self.assertIn("<ok>True</ok>", xml_res.text)

                    not_acc = await client.get("/neg/", headers={"accept": "image/png"})
                    self.assertEqual(not_acc.status_code, 406)

    async def test_sqlite_transaction_and_postgres_redis_drivers(self) -> None:
        async with TestApplication(
            Module(imports=[DatabaseModule.for_root(":memory:", global_module=True)])(
                type("DbApp", (), {})
            )
        ) as app:
            db = await app.resolve(DatabaseAdapter)
            assert isinstance(db, SqliteDatabase)
            await db.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
            async with db.transaction():
                await db.execute("INSERT INTO items (id, name) VALUES (?, ?)", (1, "a"))
            with self.assertRaises(RuntimeError):
                async with db.transaction():
                    await db.execute(
                        "INSERT INTO items (id, name) VALUES (?, ?)", (2, "b")
                    )
                    raise RuntimeError("rollback")
            rows = await db.fetch_all("SELECT id, name FROM items")
            self.assertEqual(rows, [{"id": 1, "name": "a"}])

        # Verify DatabaseModule auto-selection for postgres DSN
        pg_dyn = DatabaseModule.for_root("postgresql://user:pass@localhost/db")
        self.assertIn(PostgresDatabase, pg_dyn.exports)

        # Mock asyncpg and redis.asyncio to verify driver integration without servers
        class _FakeTx:
            async def __aenter__(self) -> _FakeTx:
                return self

            async def __aexit__(self, *_: object) -> None:
                return None

        class _FakeConn:
            async def execute(self, sql: str, *params: object) -> str:
                del sql, params
                return "INSERT 0 1"

            async def fetch(self, sql: str, *params: object) -> list[dict[str, object]]:
                del sql, params
                return [{"id": 1}]

            async def fetchrow(self, sql: str, *params: object) -> dict[str, object]:
                del sql, params
                return {"id": 1}

            def transaction(self) -> _FakeTx:
                return _FakeTx()

        class _FakeAcquire:
            async def __aenter__(self) -> _FakeConn:
                return _FakeConn()

            async def __aexit__(self, *_: object) -> None:
                return None

        class _FakePool:
            def acquire(self) -> _FakeAcquire:
                return _FakeAcquire()

            async def close(self) -> None:
                return None

        fake_asyncpg = types.ModuleType("asyncpg")

        async def _create_pool(*args: object, **kwargs: object) -> _FakePool:
            del args, kwargs
            return _FakePool()

        fake_asyncpg.__dict__["create_pool"] = _create_pool

        class _FakeRedisClient:
            def __init__(self) -> None:
                self.kv: dict[str, str] = {}
                self.lists: dict[str, list[bytes]] = {}

            async def get(self, key: str) -> str | None:
                return self.kv.get(key)

            async def set(self, key: str, value: str, *, px: int | None = None) -> None:
                del px
                self.kv[key] = value

            async def delete(self, key: str) -> None:
                self.kv.pop(key, None)

            async def flushdb(self) -> None:
                self.kv.clear()

            async def rpush(self, key: str, value: str) -> int:
                bucket = self.lists.setdefault(key, [])
                bucket.append(value.encode("utf-8"))
                return len(bucket)

            async def lpop(self, key: str) -> bytes | None:
                bucket = self.lists.get(key, [])
                return bucket.pop(0) if bucket else None

            async def llen(self, key: str) -> int:
                return len(self.lists.get(key, []))

            async def lrange(self, key: str, start: int, end: int) -> list[bytes]:
                bucket = self.lists.get(key, [])
                return bucket[start : None if end == -1 else end + 1]

            async def script_load(self, script: str) -> str:
                return f"sha:{len(script)}"

            async def eval(self, script: str, numkeys: int, *args: str | int) -> str:
                del script, numkeys, args
                return "eval-ok"

            async def evalsha(self, sha: str, numkeys: int, *args: str) -> str:
                del sha, numkeys, args
                return "ok"

            async def aclose(self) -> None:
                return None

        fake_redis_async = types.ModuleType("redis.asyncio")
        fake_redis_async.__dict__["from_url"] = lambda url, decode_responses=True: (
            _FakeRedisClient()
        )
        fake_redis_pkg = types.ModuleType("redis")
        fake_redis_pkg.__dict__["asyncio"] = fake_redis_async

        old_asyncpg = sys.modules.get("asyncpg")
        old_redis = sys.modules.get("redis")
        old_redis_async = sys.modules.get("redis.asyncio")
        sys.modules["asyncpg"] = fake_asyncpg
        sys.modules["redis"] = fake_redis_pkg
        sys.modules["redis.asyncio"] = fake_redis_async
        try:
            pg = PostgresDatabase(DatabaseConfig("postgresql://localhost/test"))
            await pg.on_module_init()
            self.assertEqual(await pg.execute("INSERT INTO t VALUES (1)"), 1)
            self.assertEqual(await pg.fetch_all("SELECT 1"), [{"id": 1}])
            self.assertEqual(await pg.fetch_one("SELECT 1"), {"id": 1})
            async with pg.transaction() as tx:
                self.assertEqual(await tx.execute("INSERT INTO t VALUES (1)"), 1)
                self.assertEqual(await tx.fetch_all("SELECT 1"), [{"id": 1}])
                self.assertEqual(await tx.fetch_one("SELECT 1"), {"id": 1})
                await tx.close()
            await pg.close()

            rc = RedisCacheStore(RedisConfig("redis://localhost:6379/0"))
            await rc.on_module_init()
            await rc.set("k", "v", ttl_seconds=5)
            self.assertEqual(await rc.get("k"), "v")
            await rc.delete("k")
            self.assertIsNone(await rc.get("k"))
            await rc.clear()
            await rc.close()

            q_client = RedisAsyncioQueueClient("redis://localhost:6379/0")
            self.assertEqual(await q_client.rpush("q", "job1"), 1)
            self.assertEqual(await q_client.llen("q"), 1)
            self.assertEqual(await q_client.lrange("q", 0, -1), ["job1"])
            self.assertEqual(await q_client.lpop("q"), "job1")
            sha = await q_client.register_script("return 1")
            self.assertEqual(await q_client.evalsha(sha, 0), "ok")
            self.assertEqual(await q_client.eval("return 1", 0), "eval-ok")
            await q_client.close()

            mem_mod = RedisModule.for_root(driver="memory")
            self.assertIn(InMemoryCacheStore, mem_mod.exports)
            red_mod = RedisModule.for_root(driver="redis")
            self.assertIn(RedisCacheStore, red_mod.exports)
        finally:
            for mod_name, prev in (
                ("asyncpg", old_asyncpg),
                ("redis", old_redis),
                ("redis.asyncio", old_redis_async),
            ):
                if prev is None:
                    sys.modules.pop(mod_name, None)
                else:
                    sys.modules[mod_name] = prev

    async def test_additional_parity_branches(self) -> None:
        @Controller("/extra/{item_id}")
        class _ExtraController:
            @Get("/")
            async def get_extra(
                self,
                info: Annotated[str, Depends(_extract_all, use_cache=False)],
            ) -> dict[str, str]:
                return {"info": info}

        @Module(controllers=[_ExtraController], providers=[_HelperSvc])
        class _ExtraApp:
            pass

        async with TestApplication(_ExtraApp) as app:
            client = app.create_http_client()
            res = await client.get(
                "/extra/42/",
                headers={"x-trace": "abc", "cookie": "sess=xyz"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json(), {"info": "svc:42:abc:xyz"})

        # Field constraints + Literal + Union + Missing + dict + filter_response_model
        from aether_http.exceptions import RequestValidationError
        from aether_http.pipes import ArgumentMetadata, ValidationPipe

        @dataclass(frozen=True, slots=True)
        class _RangeDto:
            count: Annotated[int, Field(ge=1, lt=10)]
            tags: Annotated[list[str], Field(min_length=1, max_length=2)]
            meta: dict[str, int]
            code: Annotated[str, Field(pattern=r"^[A-Z]+$")]
            mode: Literal["a", "b"]
            val: int | str

        pipe = ValidationPipe()
        meta = ArgumentMetadata(type="body", metatype=_RangeDto, data="body")
        ok_dto = pipe.transform(
            {
                "count": 5,
                "tags": ["x"],
                "meta": {"k": "2"},
                "code": "OK",
                "mode": "a",
                "val": 10,
            },
            meta,
        )
        assert isinstance(ok_dto, _RangeDto)
        self.assertEqual(ok_dto.meta, {"k": 2})

        for bad_payload in (
            {
                "count": 0,
                "tags": ["x"],
                "meta": {},
                "code": "OK",
                "mode": "a",
                "val": 1,
            },
            {
                "count": 10,
                "tags": ["x"],
                "meta": {},
                "code": "OK",
                "mode": "a",
                "val": 1,
            },
            {
                "count": 5,
                "tags": ["x"],
                "meta": {},
                "code": "bad",
                "mode": "a",
                "val": 1,
            },
            {
                "count": 5,
                "tags": ["x"],
                "meta": {},
                "code": "OK",
                "mode": "z",
                "val": 1,
            },
            {
                "count": 5,
                "tags": ["a", "b", "c"],
                "meta": {},
                "code": "OK",
                "mode": "a",
                "val": 1,
            },
            {
                "count": 5,
                "tags": ["x"],
                "meta": {},
                "code": "OK",
                "mode": "a",
                "val": None,
            },
            {"count": 5, "unknown": 1},
            {"count": 5},
        ):
            with self.assertRaises(RequestValidationError):
                pipe.transform(bad_payload, meta)

        # Problem details with validation errors + OAuth2 auto_error=False
        from aether_http import ASGIAdapter
        from aether_testing import TestHttpClient

        @Controller("/pd")
        class _PdController:
            @Post("/")
            async def create(
                self, dto: Annotated[_CreateItemDto, Body()]
            ) -> dict[str, str]:
                return {"name": dto.name}

        @Module(controllers=[_PdController])
        class _PdApp:
            pass

        async with TestApplication(_PdApp) as pd_app:
            pd_asgi = ASGIAdapter(pd_app.application, problem_details=True)
            async with TestHttpClient(pd_asgi) as pd_client:
                pd_res = await pd_client.post("/pd/", json={"name": "x", "price": 1})
                self.assertEqual(pd_res.status_code, 422)
                pd_json = pd_res.json()
                assert isinstance(pd_json, dict)
                self.assertIn("errors", pd_json)

        opt_oauth = OAuth2PasswordBearer("/tok", auto_error=False)
        self.assertIsNone(
            opt_oauth(types.SimpleNamespace(headers={}))  # type: ignore[arg-type]
        )

        # Additional filter_response_model & negotiation/range branches
        self.assertEqual(
            filter_response_model(
                [{"id": 1, "name": "a", "secret": "x"}],
                Annotated[list[_PublicUserDto], Field(min_length=1)],
            ),
            [{"id": 1, "name": "a"}],
        )
        self.assertEqual(filter_response_model({"a": 1}, object), {"a": 1})
        self.assertIsNone(negotiate_media_type(None, ()))
        self.assertEqual(negotiate_response("text/plain", "hello").body, b"hello")
        self.assertEqual(
            negotiate_response("text/html", "<b>hi</b>").body,
            b"<pre>&lt;b&gt;hi&lt;/b&gt;</pre>",
        )
        self.assertIn(
            b"<item>1</item>",
            negotiate_response("application/xml", [1, 2]).body,
        )
        self.assertEqual(negotiate_media_type("application/*"), "application/json")
        self.assertEqual(
            negotiate_media_type("text/plain;q=0, application/json;q=0.8"),
            "application/json",
        )
        with self.assertRaises(RequestValidationError):
            _RangeDto_gt = ArgumentMetadata(
                type="custom",
                metatype=Annotated[int, Field(gt=5, le=10)],
                data="n",
            )
            pipe.transform(11, _RangeDto_gt)
        with self.assertRaises(RequestValidationError):
            pipe.transform(
                5,
                ArgumentMetadata(
                    type="custom",
                    metatype=Annotated[int, Field(gt=5, le=10)],
                    data="n",
                ),
            )
        with tempfile.TemporaryDirectory() as tmp_dir2:
            p2 = Path(tmp_dir2) / "g.bin"
            p2.write_bytes(b"012345")
            self.assertEqual(FileResponse(p2, range_header="bytes=0").status_code, 416)
            self.assertEqual(FileResponse(p2, range_header="bytes=-0").status_code, 416)
            self.assertEqual(
                FileResponse(p2, range_header="bytes=a-b").status_code, 416
            )

        self.assertEqual(
            filter_response_model(_PublicUserDto(id=1, name="a"), _PublicUserDto),
            {"id": 1, "name": "a"},
        )
        self.assertIsNone(filter_response_model(None, _PublicUserDto | None))

        # Negotiation + open-ended range + missing drivers
        self.assertEqual(
            negotiate_media_type("text/*;q=0.9, application/json;q=0.5"),
            "text/plain",
        )
        self.assertEqual(negotiate_media_type("*/*"), "application/json")
        self.assertIn(
            b"custom",
            negotiate_response(
                "text/custom",
                "custom",
                formatters={"text/custom": lambda v: str(v).encode("utf-8")},
            ).body,
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            p = Path(tmp_dir) / "f.bin"
            p.write_bytes(b"abcdef")
            self.assertEqual(FileResponse(p, range_header="bytes=2-").body, b"cdef")
            self.assertEqual(FileResponse(p, range_header="bytes=bad").status_code, 416)

        pg_missing = PostgresDatabase(DatabaseConfig("postgresql://localhost/x"))
        with self.assertRaises(RuntimeError):
            await pg_missing.on_module_init()
        rc_missing = RedisCacheStore(RedisConfig("redis://localhost:6379/0"))
        with self.assertRaises(RuntimeError):
            await rc_missing.on_module_init()
        q_missing = RedisAsyncioQueueClient("redis://localhost:6379/0")
        with self.assertRaises(RuntimeError):
            await q_missing.rpush("k", "v")

    async def test_review_comment_fixes(self) -> None:
        # 1. Background task failure does not abort later tasks
        bg_ran: list[str] = []

        def failing_task() -> None:
            bg_ran.append("fail")
            raise RuntimeError("boom")

        def later_task() -> None:
            bg_ran.append("later")

        bg = BackgroundTasks()
        bg.add_task(failing_task)
        bg.add_task(later_task)
        await bg.run_all()
        self.assertEqual(bg_ran, ["fail", "later"])

        # 2. Class dependency __init__ coercion + missing required query -> 422
        from aether_http import ApiBearerAuth, ApiExcludeEndpoint

        @Controller("/rev")
        class _RevController:
            @Get("/paged")
            async def paged(
                self, dep: Annotated[_PaginationDep, Depends(_PaginationDep)]
            ) -> dict[str, int]:
                return {"page": dep.page, "size": dep.size}

            @Get("/hidden")
            @ApiExcludeEndpoint()
            @ApiBearerAuth("HiddenOnlyScheme")
            async def hidden(self) -> dict[str, str]:
                return {"secret": "ok"}

        @Module(controllers=[_RevController])
        class _RevApp:
            pass

        async with TestApplication(_RevApp) as app:
            client = app.create_http_client(openapi_url="/openapi.json")
            ok = await client.get("/rev/paged", query={"page": "3"})
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json(), {"page": 3, "size": 10})

            missing = await client.get("/rev/paged")
            self.assertEqual(missing.status_code, 422)

            spec = (await client.get("/openapi.json")).json()
            assert isinstance(spec, dict)
            components = spec.get("components", {})
            assert isinstance(components, dict)
            schemes = components.get("securitySchemes", {})
            assert isinstance(schemes, dict)
            self.assertNotIn("HiddenOnlyScheme", schemes)

        # 3. Union response_model filtering + required field validation
        self.assertEqual(
            filter_response_model(_DogDto(barks=4), _CatDto | _DogDto),
            {"barks": 4},
        )
        self.assertEqual(
            filter_response_model({"barks": 5, "extra": "drop"}, _CatDto | _DogDto),
            {"barks": 5},
        )
        with self.assertRaises(ValueError):
            filter_response_model({"id": 1}, _PublicUserDto)
        self.assertEqual(
            filter_response_model(
                ({"id": 1, "name": "a", "extra": 0},), tuple[_PublicUserDto, ...]
            ),
            ({"id": 1, "name": "a"},),
        )

        # 4. Union constraint is not masked by later union branch
        from aether_http.exceptions import RequestValidationError
        from aether_http.pipes import ArgumentMetadata, ValidationPipe

        union_pipe = ValidationPipe()
        with self.assertRaises(RequestValidationError):
            union_pipe.transform(
                3,
                ArgumentMetadata(
                    type="custom",
                    metatype=Annotated[int | str, Field(gt=5)],
                    data="v",
                ),
            )

        # 5. Accept q=0 exclusion respected even with */*
        self.assertEqual(
            negotiate_media_type("application/json;q=0, */*;q=1"),
            "text/plain",
        )
        self.assertIsNone(negotiate_media_type("*/*;q=0"))

        # 6. Yield dependency stays alive until StreamingResponse completes
        from aether_http import ASGIAdapter

        stream_events: list[str] = []

        def _stream_resource() -> Iterator[str]:
            stream_events.append("dep:open")
            try:
                yield "open-handle"
            finally:
                stream_events.append("dep:closed")

        @Controller("/stream-dep")
        class _StreamDepController:
            @Get("/")
            async def stream(
                self,
                bg: BackgroundTasks,
                handle: object = Depends(_stream_resource),
            ) -> StreamingResponse:
                bg.add_task(lambda: stream_events.append("bg:after-stream"))

                async def _chunks() -> AsyncIterator[bytes]:
                    stream_events.append(f"chunk:{handle}")
                    yield b"part"

                return StreamingResponse(_chunks())

        @Module(controllers=[_StreamDepController])
        class _StreamApp:
            pass

        async with TestApplication(_StreamApp) as stream_app:
            client = stream_app.create_http_client()
            sres = await client.get("/stream-dep/")
            self.assertEqual(sres.status_code, 200)
            self.assertEqual(sres.body, b"part")
            self.assertEqual(
                stream_events,
                ["dep:open", "chunk:open-handle", "dep:closed", "bg:after-stream"],
            )

            # Also verify handle_direct defers BackgroundTasks until stream consumed
            stream_events.clear()
            direct_adapter = ASGIAdapter(stream_app.application)
            direct_resp = await direct_adapter.handle_direct("GET", "/stream-dep/")
            assert isinstance(direct_resp, StreamingResponse)
            self.assertEqual(stream_events, ["dep:open"])
            chunks = [c async for c in direct_resp.content]
            self.assertEqual(chunks, [b"part"])
            self.assertEqual(
                stream_events,
                ["dep:open", "chunk:open-handle", "dep:closed", "bg:after-stream"],
            )
