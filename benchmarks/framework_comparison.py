# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""In-process benchmark comparing Aether against FastAPI, Flask, and Django."""

from __future__ import annotations

import argparse
import asyncio
import importlib
import io
import time
from typing import Annotated

from aether import Application, Injectable, Module
from aether_http import ASGIAdapter, Controller, Get, Param, Query


@Injectable()
class _GreetingService:
    """Simple DI service used by the Aether benchmark controller."""

    def greet(self, item_id: int, suffix: str) -> dict[str, object]:
        """Return a JSON-serializable greeting payload."""
        return {"id": item_id, "suffix": suffix, "ok": True}


@Controller("/items")
class _AetherBenchController:
    """Aether controller mirroring FastAPI/Flask/Django benchmark routes."""

    def __init__(self, service: _GreetingService) -> None:
        """Inject greeting service."""
        self._service = service

    @Get("/{item_id}")
    async def get_item(
        self,
        item_id: Annotated[int, Param()],
        suffix: Annotated[str, Query()] = "v1",
    ) -> dict[str, object]:
        """Return typed path + query JSON payload."""
        return self._service.greet(item_id, suffix)


@Module(controllers=[_AetherBenchController], providers=[_GreetingService])
class _AetherBenchModule:
    """Root module for the Aether comparison benchmark."""


async def _call_asgi(
    app: object,
    path: str,
    query: bytes = b"suffix=bench",
) -> int:
    scope: dict[str, object] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query,
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }
    status_code = 0

    async def receive() -> dict[str, object]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, object]) -> None:
        nonlocal status_code
        if message.get("type") == "http.response.start":
            raw_status = message.get("status", 0)
            status_code = int(raw_status) if isinstance(raw_status, int) else 0

    if not callable(app):
        raise TypeError("ASGI app must be callable")
    await app(scope, receive, send)
    return status_code


def _call_wsgi(app: object, path: str, query: str = "suffix=bench") -> int:
    environ: dict[str, object] = {
        "REQUEST_METHOD": "GET",
        "SCRIPT_NAME": "",
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "SERVER_NAME": "testserver",
        "SERVER_PORT": "80",
        "SERVER_PROTOCOL": "HTTP/1.1",
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": "http",
        "wsgi.input": io.BytesIO(b""),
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


async def _bench_aether(iterations: int) -> tuple[float, float]:
    t0 = time.perf_counter()
    application = Application(_AetherBenchModule, title="Bench")
    adapter = ASGIAdapter(application)
    await application.start()
    startup_ms = (time.perf_counter() - t0) * 1000.0
    try:
        # Warmup
        await _call_asgi(adapter, "/items/42")
        t1 = time.perf_counter()
        for _ in range(iterations):
            status = await _call_asgi(adapter, "/items/42")
            if status != 200:
                raise RuntimeError(f"Aether returned {status}")
        elapsed = time.perf_counter() - t1
        return startup_ms, iterations / elapsed
    finally:
        await application.close()


async def _bench_fastapi(iterations: int) -> tuple[float, float] | None:
    try:
        fastapi_mod = importlib.import_module("fastapi")
    except ImportError:
        return None
    fastapi_cls = fastapi_mod.FastAPI
    t0 = time.perf_counter()
    app = fastapi_cls()

    async def get_item(item_id: int, suffix: str = "v1") -> dict[str, object]:
        return {"id": item_id, "suffix": suffix, "ok": True}

    app.get("/items/{item_id}")(get_item)
    startup_ms = (time.perf_counter() - t0) * 1000.0
    await _call_asgi(app, "/items/42")
    t1 = time.perf_counter()
    for _ in range(iterations):
        status = await _call_asgi(app, "/items/42")
        if status != 200:
            raise RuntimeError(f"FastAPI returned {status}")
    elapsed = time.perf_counter() - t1
    return startup_ms, iterations / elapsed


def _bench_flask(iterations: int) -> tuple[float, float] | None:
    try:
        flask_mod = importlib.import_module("flask")
    except ImportError:
        return None
    flask_cls = flask_mod.Flask
    request_obj = flask_mod.request
    jsonify_fn = flask_mod.jsonify
    t0 = time.perf_counter()
    app = flask_cls("bench")

    @app.get("/items/<int:item_id>")
    def get_item(item_id: int) -> object:
        suffix = request_obj.args.get("suffix", "v1")
        return jsonify_fn({"id": item_id, "suffix": suffix, "ok": True})

    startup_ms = (time.perf_counter() - t0) * 1000.0
    _call_wsgi(app, "/items/42")
    t1 = time.perf_counter()
    for _ in range(iterations):
        status = _call_wsgi(app, "/items/42")
        if status != 200:
            raise RuntimeError(f"Flask returned {status}")
    elapsed = time.perf_counter() - t1
    return startup_ms, iterations / elapsed


def _bench_django(iterations: int) -> tuple[float, float] | None:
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

    def get_item(request: object, item_id: int) -> object:
        get_params = request.GET
        suffix = get_params.get("suffix", "v1")
        return json_response_cls({"id": item_id, "suffix": suffix, "ok": True})

    t0 = time.perf_counter()
    if not settings.configured:
        settings.configure(
            DEBUG=False,
            SECRET_KEY="bench-secret-key",
            ALLOWED_HOSTS=["*"],
            ROOT_URLCONF=__name__,
        )
    globals()["urlpatterns"] = [path_fn("items/<int:item_id>", get_item)]
    django_mod.setup()
    app = get_wsgi()
    startup_ms = (time.perf_counter() - t0) * 1000.0
    _call_wsgi(app, "/items/42")
    t1 = time.perf_counter()
    for _ in range(iterations):
        status = _call_wsgi(app, "/items/42")
        if status != 200:
            raise RuntimeError(f"Django returned {status}")
    elapsed = time.perf_counter() - t1
    return startup_ms, iterations / elapsed


async def run_all(iterations: int) -> None:
    """Run available framework benchmarks and print a Markdown summary table."""
    aether_res = await _bench_aether(iterations)
    fastapi_res = await _bench_fastapi(iterations)
    flask_res = _bench_flask(iterations)
    django_res = _bench_django(iterations)

    print(f"\nFramework Comparison ({iterations} in-process requests):\n")
    print("| Framework | Startup (ms) | Throughput (req/s) |")
    print("|---|---:|---:|")
    rows: list[tuple[str, tuple[float, float] | None]] = [
        ("Aether (ASGI + DI)", aether_res),
        ("FastAPI (ASGI)", fastapi_res),
        ("Flask (WSGI)", flask_res),
        ("Django (WSGI)", django_res),
    ]
    for name, metrics in rows:
        if metrics is None:
            print(f"| {name} | skipped | skipped |")
        else:
            print(f"| {name} | {metrics[0]:.2f} | {metrics[1]:,.0f} |")


def main() -> int:
    """Parse CLI arguments and run the framework comparison benchmark."""
    parser = argparse.ArgumentParser(description="Aether vs FastAPI/Flask/Django")
    parser.add_argument("--iterations", type=int, default=2000)
    args = parser.parse_args()
    asyncio.run(run_all(args.iterations))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
