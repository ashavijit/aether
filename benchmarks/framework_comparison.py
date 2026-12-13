# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Multi-aspect backend benchmark: Aether vs FastAPI, Flask, and Django."""

from __future__ import annotations

import argparse
import asyncio
import importlib
import io
import json
import time
import tracemalloc
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from aether import Application, Injectable, Module
from aether_http import (
    ASGIAdapter,
    Body,
    Controller,
    Get,
    Param,
    Post,
    Query,
    RequestIdMiddleware,
    SecurityHeadersMiddleware,
)


@dataclass(frozen=True, slots=True)
class _ItemPayload:
    name: str
    price: float
    active: bool = True


@dataclass(frozen=True, slots=True)
class _ScenarioStats:
    rps: float
    p50_us: float
    p95_us: float
    p99_us: float
    peak_kb: float


@dataclass(frozen=True, slots=True)
class _FrameworkReport:
    name: str
    startup_ms: float
    simple_get: _ScenarioStats
    params_get: _ScenarioStats
    json_post: _ScenarioStats
    middleware_get: _ScenarioStats
    concurrent_rps: float | None


@Injectable()
class _GreetingService:
    """Simple DI service used by the Aether benchmark controller."""

    def ping(self) -> dict[str, object]:
        """Return a minimal JSON payload."""
        return {"ok": True}

    def greet(self, item_id: int, suffix: str) -> dict[str, object]:
        """Return a parameterized JSON payload."""
        return {"id": item_id, "suffix": suffix, "ok": True}

    def create(self, payload: _ItemPayload) -> dict[str, object]:
        """Return validated payload summary."""
        return {"name": payload.name, "price": payload.price, "active": payload.active}


@Controller("/items")
class _AetherBenchController:
    """Aether controller mirroring FastAPI/Flask/Django benchmark routes."""

    def __init__(self, service: _GreetingService) -> None:
        """Inject greeting service."""
        self._service = service

    @Get("/ping")
    async def ping(self) -> dict[str, object]:
        """Handle simple JSON GET."""
        return self._service.ping()

    @Get("/{item_id}")
    async def get_item(
        self,
        item_id: Annotated[int, Param()],
        suffix: Annotated[str, Query()] = "v1",
    ) -> dict[str, object]:
        """Handle typed path and query extraction."""
        return self._service.greet(item_id, suffix)

    @Post("/")
    async def create_item(
        self, payload: Annotated[_ItemPayload, Body()]
    ) -> dict[str, object]:
        """Handle JSON body parsing and dataclass validation."""
        return self._service.create(payload)


@Module(controllers=[_AetherBenchController], providers=[_GreetingService])
class _AetherBenchModule:
    """Root module for the Aether comparison benchmark."""


def _percentile(sorted_samples: list[float], pct: float) -> float:
    if not sorted_samples:
        return 0.0
    index = min(
        len(sorted_samples) - 1,
        max(0, int((pct / 100.0) * len(sorted_samples))),
    )
    return sorted_samples[index]


async def _measure_async(
    iterations: int,
    call: Callable[[], Awaitable[int]],
    expected_status: int = 200,
) -> _ScenarioStats:
    await call()
    latencies = [0.0] * iterations
    tracemalloc.start()
    t_total_start = time.perf_counter()
    for index in range(iterations):
        t0 = time.perf_counter()
        status = await call()
        t1 = time.perf_counter()
        if status != expected_status:
            raise RuntimeError(f"Expected {expected_status}, got {status}")
        latencies[index] = (t1 - t0) * 1_000_000.0
    elapsed = time.perf_counter() - t_total_start
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    latencies.sort()
    return _ScenarioStats(
        rps=iterations / elapsed if elapsed > 0 else 0.0,
        p50_us=_percentile(latencies, 50.0),
        p95_us=_percentile(latencies, 95.0),
        p99_us=_percentile(latencies, 99.0),
        peak_kb=peak_bytes / 1024.0,
    )


def _measure_sync(
    iterations: int,
    call: Callable[[], int],
    expected_status: int = 200,
) -> _ScenarioStats:
    call()
    latencies = [0.0] * iterations
    tracemalloc.start()
    t_total_start = time.perf_counter()
    for index in range(iterations):
        t0 = time.perf_counter()
        status = call()
        t1 = time.perf_counter()
        if status != expected_status:
            raise RuntimeError(f"Expected {expected_status}, got {status}")
        latencies[index] = (t1 - t0) * 1_000_000.0
    elapsed = time.perf_counter() - t_total_start
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    latencies.sort()
    return _ScenarioStats(
        rps=iterations / elapsed if elapsed > 0 else 0.0,
        p50_us=_percentile(latencies, 50.0),
        p95_us=_percentile(latencies, 95.0),
        p99_us=_percentile(latencies, 99.0),
        peak_kb=peak_bytes / 1024.0,
    )


async def _call_asgi(
    app: object,
    method: str,
    path: str,
    query: bytes = b"",
    body: bytes = b"",
) -> int:
    headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
    if body:
        headers.append((b"content-type", b"application/json"))
        headers.append((b"content-length", str(len(body)).encode("ascii")))
    scope: dict[str, object] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query,
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }
    status_code = 0
    sent_body = False

    async def receive() -> dict[str, object]:
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, object]) -> None:
        nonlocal status_code
        if message.get("type") == "http.response.start":
            raw_status = message.get("status", 0)
            status_code = int(raw_status) if isinstance(raw_status, int) else 0

    if not callable(app):
        raise TypeError("ASGI app must be callable")
    await app(scope, receive, send)
    return status_code


def _call_wsgi(
    app: object,
    method: str,
    path: str,
    query: str = "",
    body: bytes = b"",
) -> int:
    environ: dict[str, object] = {
        "REQUEST_METHOD": method,
        "SCRIPT_NAME": "",
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "CONTENT_TYPE": "application/json" if body else "",
        "CONTENT_LENGTH": str(len(body)),
        "SERVER_NAME": "testserver",
        "SERVER_PORT": "80",
        "SERVER_PROTOCOL": "HTTP/1.1",
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": "http",
        "wsgi.input": io.BytesIO(body),
        "wsgi.errors": io.StringIO(),
        "wsgi.multithread": False,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }
    status_code = 0

    def start_response(
        status: str,
        headers: list[tuple[str, str]],
        exc_info: object = None,
    ) -> None:
        nonlocal status_code
        del headers, exc_info
        status_code = int(status.split(" ", 1)[0])

    if not callable(app):
        raise TypeError("WSGI app must be callable")
    chunks = app(environ, start_response)
    for _ in chunks:
        pass
    close = getattr(chunks, "close", None)
    if callable(close):
        close()
    return status_code


async def _bench_aether(iterations: int) -> _FrameworkReport:
    t0 = time.perf_counter()
    app = Application(_AetherBenchModule, title="Bench")
    adapter = ASGIAdapter(app)
    await app.start()
    startup_ms = (time.perf_counter() - t0) * 1000.0
    post_body = b'{"name":"widget","price":19.5,"active":true}'
    try:
        simple_get = await _measure_async(
            iterations, lambda: _call_asgi(adapter, "GET", "/items/ping")
        )
        params_get = await _measure_async(
            iterations,
            lambda: _call_asgi(adapter, "GET", "/items/42", b"suffix=bench"),
        )
        json_post = await _measure_async(
            iterations,
            lambda: _call_asgi(adapter, "POST", "/items", body=post_body),
            expected_status=201,
        )

        mw_app = Application(_AetherBenchModule, title="BenchMW")
        mw_adapter = ASGIAdapter(mw_app)
        mw_adapter.use(RequestIdMiddleware())
        mw_adapter.use(SecurityHeadersMiddleware())
        await mw_app.start()
        try:
            middleware_get = await _measure_async(
                iterations, lambda: _call_asgi(mw_adapter, "GET", "/items/ping")
            )
        finally:
            await mw_app.close()

        t_conc = time.perf_counter()
        await asyncio.gather(
            *[_call_asgi(adapter, "GET", "/items/ping") for _ in range(200)]
        )
        conc_rps = 200.0 / (time.perf_counter() - t_conc)

        return _FrameworkReport(
            name="Aether (ASGI + DI)",
            startup_ms=startup_ms,
            simple_get=simple_get,
            params_get=params_get,
            json_post=json_post,
            middleware_get=middleware_get,
            concurrent_rps=conc_rps,
        )
    finally:
        await app.close()


async def _bench_fastapi(iterations: int) -> _FrameworkReport | None:
    try:
        fastapi_mod = importlib.import_module("fastapi")
        pydantic_mod = importlib.import_module("pydantic")
    except ImportError:
        return None
    fastapi_cls = fastapi_mod.FastAPI
    base_model_cls = pydantic_mod.BaseModel

    class FastItem(base_model_cls):  # type: ignore[misc, valid-type]
        name: str
        price: float
        active: bool = True

    t0 = time.perf_counter()
    app = fastapi_cls()

    async def ping() -> dict[str, object]:
        return {"ok": True}

    async def get_item(item_id: int, suffix: str = "v1") -> dict[str, object]:
        return {"id": item_id, "suffix": suffix, "ok": True}

    async def create_item(payload: object) -> dict[str, object]:
        return {
            "name": payload.name,
            "price": payload.price,
            "active": payload.active,
        }

    create_item.__annotations__["payload"] = FastItem

    app.get("/items/ping")(ping)
    app.get("/items/{item_id}")(get_item)
    app.post("/items", status_code=201)(create_item)
    startup_ms = (time.perf_counter() - t0) * 1000.0
    post_body = b'{"name":"widget","price":19.5,"active":true}'

    simple_get = await _measure_async(
        iterations, lambda: _call_asgi(app, "GET", "/items/ping")
    )
    params_get = await _measure_async(
        iterations, lambda: _call_asgi(app, "GET", "/items/42", b"suffix=bench")
    )
    json_post = await _measure_async(
        iterations,
        lambda: _call_asgi(app, "POST", "/items", body=post_body),
        expected_status=201,
    )

    mw_app = fastapi_cls()
    mw_app.get("/items/ping")(ping)

    @mw_app.middleware("http")
    async def req_id_mw(
        request: object, call_next: Callable[[object], Awaitable[object]]
    ) -> object:
        response = await call_next(request)
        headers = response.headers
        headers["x-request-id"] = "bench"
        return response

    @mw_app.middleware("http")
    async def sec_mw(
        request: object, call_next: Callable[[object], Awaitable[object]]
    ) -> object:
        response = await call_next(request)
        headers = response.headers
        headers["x-content-type-options"] = "nosniff"
        return response

    middleware_get = await _measure_async(
        iterations, lambda: _call_asgi(mw_app, "GET", "/items/ping")
    )

    t_conc = time.perf_counter()
    await asyncio.gather(*[_call_asgi(app, "GET", "/items/ping") for _ in range(200)])
    conc_rps = 200.0 / (time.perf_counter() - t_conc)

    return _FrameworkReport(
        name="FastAPI (ASGI)",
        startup_ms=startup_ms,
        simple_get=simple_get,
        params_get=params_get,
        json_post=json_post,
        middleware_get=middleware_get,
        concurrent_rps=conc_rps,
    )


def _bench_flask(iterations: int) -> _FrameworkReport | None:
    try:
        flask_mod = importlib.import_module("flask")
    except ImportError:
        return None
    flask_cls = flask_mod.Flask
    request_obj = flask_mod.request
    jsonify_fn = flask_mod.jsonify

    t0 = time.perf_counter()
    app = flask_cls("bench")

    @app.get("/items/ping")
    def ping() -> object:
        return jsonify_fn({"ok": True})

    @app.get("/items/<int:item_id>")
    def get_item(item_id: int) -> object:
        suffix = request_obj.args.get("suffix", "v1")
        return jsonify_fn({"id": item_id, "suffix": suffix, "ok": True})

    @app.post("/items")
    def create_item() -> tuple[object, int]:
        data = request_obj.get_json(force=True)
        return (
            jsonify_fn(
                {
                    "name": str(data["name"]),
                    "price": float(data["price"]),
                    "active": bool(data.get("active", True)),
                }
            ),
            201,
        )

    startup_ms = (time.perf_counter() - t0) * 1000.0
    post_body = b'{"name":"widget","price":19.5,"active":true}'
    simple_get = _measure_sync(
        iterations, lambda: _call_wsgi(app, "GET", "/items/ping")
    )
    params_get = _measure_sync(
        iterations, lambda: _call_wsgi(app, "GET", "/items/42", "suffix=bench")
    )
    json_post = _measure_sync(
        iterations,
        lambda: _call_wsgi(app, "POST", "/items", body=post_body),
        expected_status=201,
    )

    mw_app = flask_cls("bench_mw")
    mw_app.get("/items/ping")(ping)

    @mw_app.after_request
    def add_headers(response: object) -> object:
        headers = response.headers
        headers["X-Request-Id"] = "bench"
        headers["X-Content-Type-Options"] = "nosniff"
        return response

    middleware_get = _measure_sync(
        iterations, lambda: _call_wsgi(mw_app, "GET", "/items/ping")
    )
    return _FrameworkReport(
        name="Flask (WSGI)",
        startup_ms=startup_ms,
        simple_get=simple_get,
        params_get=params_get,
        json_post=json_post,
        middleware_get=middleware_get,
        concurrent_rps=None,
    )


def _bench_django(iterations: int) -> _FrameworkReport | None:
    try:
        django_mod = importlib.import_module("django")
        conf_mod = importlib.import_module("django.conf")
        http_mod = importlib.import_module("django.http")
        urls_mod = importlib.import_module("django.urls")
        wsgi_mod = importlib.import_module("django.core.wsgi")
    except ImportError:
        return None
    settings = conf_mod.settings
    json_response_cls = http_mod.JsonResponse
    path_fn = urls_mod.path
    get_wsgi = wsgi_mod.get_wsgi_application

    def ping(request: object) -> object:
        del request
        return json_response_cls({"ok": True})

    def get_item(request: object, item_id: int) -> object:
        suffix = request.GET.get("suffix", "v1")
        return json_response_cls({"id": item_id, "suffix": suffix, "ok": True})

    def create_item(request: object) -> object:
        data = json.loads(request.body.decode("utf-8"))
        return json_response_cls(
            {
                "name": str(data["name"]),
                "price": float(data["price"]),
                "active": bool(data.get("active", True)),
            },
            status=201,
        )

    t0 = time.perf_counter()
    if not settings.configured:
        settings.configure(
            DEBUG=False,
            SECRET_KEY="bench-secret-key",
            ALLOWED_HOSTS=["*"],
            ROOT_URLCONF=__name__,
            MIDDLEWARE=[],
        )
    globals()["urlpatterns"] = [
        path_fn("items/ping", ping),
        path_fn("items/<int:item_id>", get_item),
        path_fn("items", create_item),
    ]
    django_mod.setup()
    app = get_wsgi()
    startup_ms = (time.perf_counter() - t0) * 1000.0
    post_body = b'{"name":"widget","price":19.5,"active":true}'

    simple_get = _measure_sync(
        iterations, lambda: _call_wsgi(app, "GET", "/items/ping")
    )
    params_get = _measure_sync(
        iterations, lambda: _call_wsgi(app, "GET", "/items/42", "suffix=bench")
    )
    json_post = _measure_sync(
        iterations,
        lambda: _call_wsgi(app, "POST", "/items", body=post_body),
        expected_status=201,
    )

    def wsgi_with_headers(
        environ: dict[str, object], start_response: Callable[..., object]
    ) -> object:
        def wrapped_start(
            status: str,
            headers: list[tuple[str, str]],
            exc_info: object = None,
        ) -> object:
            return start_response(
                status,
                [
                    *headers,
                    ("X-Request-Id", "bench"),
                    ("X-Content-Type-Options", "nosniff"),
                ],
                exc_info,
            )

        return app(environ, wrapped_start)

    middleware_get = _measure_sync(
        iterations, lambda: _call_wsgi(wsgi_with_headers, "GET", "/items/ping")
    )
    return _FrameworkReport(
        name="Django (WSGI)",
        startup_ms=startup_ms,
        simple_get=simple_get,
        params_get=params_get,
        json_post=json_post,
        middleware_get=middleware_get,
        concurrent_rps=None,
    )


def _fmt_stats(stats: _ScenarioStats) -> str:
    return (
        f"{stats.rps:,.0f} req/s (p50 {stats.p50_us:.1f}µs, p99 {stats.p99_us:.1f}µs)"
    )


async def run_all(iterations: int) -> None:
    """Run all multi-aspect benchmarks and print a Markdown report."""
    reports: list[_FrameworkReport] = [await _bench_aether(iterations)]
    for candidate in (
        await _bench_fastapi(iterations),
        _bench_flask(iterations),
        _bench_django(iterations),
    ):
        if candidate is not None:
            reports.append(candidate)

    print(f"\nDetailed Backend Benchmark ({iterations} reqs/scenario):\n")
    print(
        "| Framework | Startup (ms) | Simple GET | Path+Query GET | "
        "JSON POST + Validation | 2-Middleware GET | Async 200-Conc | Peak Mem (KB) |"
    )
    print("|---|---:|---|---|---|---|---:|---:|")
    for rep in reports:
        conc = (
            f"{rep.concurrent_rps:,.0f} req/s" if rep.concurrent_rps else "n/a (WSGI)"
        )
        print(
            f"| {rep.name} | {rep.startup_ms:.2f} | {_fmt_stats(rep.simple_get)} | "
            f"{_fmt_stats(rep.params_get)} | {_fmt_stats(rep.json_post)} | "
            f"{_fmt_stats(rep.middleware_get)} | {conc} | {rep.json_post.peak_kb:.1f} |"
        )


def main() -> int:
    """Parse CLI arguments and run the detailed framework comparison."""
    parser = argparse.ArgumentParser(description="Detailed backend benchmark")
    parser.add_argument("--iterations", type=int, default=2000)
    args = parser.parse_args()
    asyncio.run(run_all(args.iterations))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
