# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Live TCP HTTP/1.1 keep-alive & router benchmark: Pure Python vs Rust."""

from __future__ import annotations

import argparse
import asyncio
import importlib
import time
from dataclasses import dataclass
from typing import Annotated

from aether import Application, Injectable, Module
from aether_http import (
    AetherHttpServer,
    ASGIAdapter,
    Body,
    Controller,
    Get,
    Param,
    Post,
    Query,
    RustHttpServer,
)
from aether_http.routing import Router


@dataclass(frozen=True, slots=True)
class _BenchPayload:
    name: str
    price: float


@Injectable()
class _BenchService:
    """Simple DI service for HTTP/1.1 TCP benchmark."""

    def ping(self) -> dict[str, bool]:
        """Return minimal JSON payload."""
        return {"ok": True}

    def echo(self, payload: _BenchPayload) -> dict[str, object]:
        """Return validated payload fields."""
        return {"name": payload.name, "price": payload.price}


@Controller("/bench")
class _BenchController:
    """Controller for pure-Python vs Rust HTTP/1.1 keep-alive comparison."""

    def __init__(self, service: _BenchService) -> None:
        """Inject benchmark service."""
        self._service = service

    @Get("/ping")
    async def ping(self) -> dict[str, bool]:
        """Handle static GET."""
        return self._service.ping()

    @Get("/items/{item_id}")
    async def item(
        self,
        item_id: Annotated[int, Param()],
        suffix: Annotated[str, Query()] = "v1",
    ) -> dict[str, object]:
        """Handle parameterized GET."""
        return {"id": item_id, "suffix": suffix}

    @Post("/echo")
    async def echo(
        self, payload: Annotated[_BenchPayload, Body()]
    ) -> dict[str, object]:
        """Handle validated JSON POST."""
        return self._service.echo(payload)


@Module(controllers=[_BenchController], providers=[_BenchService])
class _BenchModule:
    """Root module for async TCP keep-alive benchmark."""


@Controller("/bench")
class _SyncBenchController:
    """Synchronous controller exercising zero-asyncio Rust start_sync."""

    def __init__(self, service: _BenchService) -> None:
        """Inject benchmark service."""
        self._service = service

    @Get("/ping")
    def ping(self) -> dict[str, bool]:
        """Handle static GET synchronously."""
        return self._service.ping()

    @Post("/echo")
    def echo(self, payload: Annotated[_BenchPayload, Body()]) -> dict[str, object]:
        """Handle validated JSON POST synchronously."""
        return self._service.echo(payload)


@Module(controllers=[_SyncBenchController], providers=[_BenchService])
class _SyncBenchModule:
    """Root module for zero-asyncio sync benchmark."""


def _percentile(sorted_samples: list[float], pct: float) -> float:
    index = min(
        len(sorted_samples) - 1,
        max(0, int((pct / 100.0) * len(sorted_samples))),
    )
    return sorted_samples[index]


async def _run_tcp_keepalive(
    port: int,
    raw_request: bytes,
    iterations: int,
) -> tuple[float, float, float]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        # Warmup
        writer.write(raw_request)
        await writer.drain()
        await reader.readuntil(b"}")

        latencies = [0.0] * iterations
        t_start = time.perf_counter()
        for idx in range(iterations):
            t0 = time.perf_counter()
            writer.write(raw_request)
            await writer.drain()
            await reader.readuntil(b"}")
            latencies[idx] = (time.perf_counter() - t0) * 1_000_000.0
        elapsed = time.perf_counter() - t_start
        latencies.sort()
        return (
            iterations / elapsed if elapsed > 0 else 0.0,
            _percentile(latencies, 50.0),
            _percentile(latencies, 99.0),
        )
    finally:
        writer.close()
        await writer.wait_closed()


async def _run_tcp_concurrent(
    port: int,
    raw_request: bytes,
    clients: int,
    requests_per_client: int,
) -> float:
    async def worker() -> None:
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            for _ in range(requests_per_client):
                writer.write(raw_request)
                await writer.drain()
                await reader.readuntil(b"}")
        finally:
            writer.close()
            await writer.wait_closed()

    t0 = time.perf_counter()
    await asyncio.gather(*[worker() for _ in range(clients)])
    elapsed = time.perf_counter() - t0
    return (clients * requests_per_client) / elapsed


async def main_async(iterations: int) -> None:
    """Run Python vs Rust HTTP/1.1 keep-alive and router benchmarks."""
    get_req = b"GET /bench/ping HTTP/1.1\r\nHost: localhost\r\n\r\n"
    post_body = b'{"name":"widget","price":19.5}'
    post_req = (
        b"POST /bench/echo HTTP/1.1\r\nHost: localhost\r\n"
        + f"Content-Length: {len(post_body)}\r\n\r\n".encode("ascii")
        + post_body
    )

    # 1. Pure Python HTTP/1.1 Server
    py_server = AetherHttpServer(
        ASGIAdapter(Application(_BenchModule)), host="127.0.0.1", port=0
    )
    await py_server.start()
    try:
        py_get = await _run_tcp_keepalive(py_server.bound_port, get_req, iterations)
        py_post = await _run_tcp_keepalive(py_server.bound_port, post_req, iterations)
        py_conc = await _run_tcp_concurrent(py_server.bound_port, get_req, 16, 100)
    finally:
        await py_server.close()

    # 2. Rust Tokio + Hyper Server (dispatching to Python controllers)
    rust_server = RustHttpServer(
        ASGIAdapter(Application(_BenchModule)), host="127.0.0.1", port=0
    )
    await rust_server.start()
    try:
        rs_get = await _run_tcp_keepalive(rust_server.bound_port, get_req, iterations)
        rs_post = await _run_tcp_keepalive(rust_server.bound_port, post_req, iterations)
        rs_conc = await _run_tcp_concurrent(rust_server.bound_port, get_req, 16, 100)
    finally:
        await rust_server.close()

    # 2b. Rust Tokio + Hyper Sync Fast Path (ZERO asyncio!)
    sync_rust_server = RustHttpServer(
        ASGIAdapter(Application(_SyncBenchModule)), host="127.0.0.1", port=0
    )
    await sync_rust_server.start()
    try:
        rs_sync_get = await _run_tcp_keepalive(
            sync_rust_server.bound_port, get_req, iterations
        )
        rs_sync_post = await _run_tcp_keepalive(
            sync_rust_server.bound_port, post_req, iterations
        )
        rs_sync_conc = await _run_tcp_concurrent(
            sync_rust_server.bound_port, get_req, 16, 100
        )
    finally:
        await sync_rust_server.close()

    # 3. Rust Edge Static Route (100% Rust, Zero-GIL)
    native_mod = importlib.import_module("aether_native")
    native_server_cls = native_mod.NativeHttpServer
    edge_server = native_server_cls()
    edge_server.add_static_route(
        "GET", "/bench/ping", 200, b'{"ok":true}', "application/json"
    )
    loop = asyncio.get_running_loop()
    edge_port = edge_server.start(
        "127.0.0.1", 0, loop.call_soon_threadsafe, lambda *args: None
    )
    try:
        edge_get = await _run_tcp_keepalive(edge_port, get_req, iterations)
        edge_conc = await _run_tcp_concurrent(edge_port, get_req, 16, 100)
    finally:
        edge_server.stop()

    # 4. Router microbenchmark (Dynamic {id} match)
    py_router = Router.from_modules((_BenchModule,))
    native_router_cls = native_mod.NativeRouter
    rs_router = native_router_cls()
    rs_router.add_route("GET", "/bench/items/{item_id}", 1)

    t_py_r = time.perf_counter()
    for _ in range(iterations * 10):
        py_router.match("GET", "/bench/items/42")
    py_router_rps = (iterations * 10) / (time.perf_counter() - t_py_r)

    t_rs_r = time.perf_counter()
    for _ in range(iterations * 10):
        rs_router.match_route("GET", "/bench/items/42")
    rs_router_rps = (iterations * 10) / (time.perf_counter() - t_rs_r)

    def fmt(stats: tuple[float, float, float]) -> str:
        return f"{stats[0]:,.0f} req/s (p50 {stats[1]:.1f}µs, p99 {stats[2]:.1f}µs)"

    print(f"\nLive TCP HTTP/1.1 Keep-Alive ({iterations} seq reqs, 16x100 conc):\n")
    print("| Engine | Simple GET (1-conn) | JSON POST (1-conn) | 16-Client Conc GET |")
    print("|---|---:|---:|---:|")
    print(
        f"| Aether Python (`AetherHttpServer`) | {fmt(py_get)} | "
        f"{fmt(py_post)} | {py_conc:,.0f} req/s |"
    )
    print(
        f"| Aether Rust Bridge (`async def`) | {fmt(rs_get)} | "
        f"{fmt(rs_post)} | {rs_conc:,.0f} req/s |"
    )
    print(
        f"| Aether Rust Sync (Zero-`asyncio`) | {fmt(rs_sync_get)} | "
        f"{fmt(rs_sync_post)} | {rs_sync_conc:,.0f} req/s |"
    )
    print(
        f"| Aether Rust Edge (Zero-GIL Static) | {fmt(edge_get)} | "
        f"n/a | {edge_conc:,.0f} req/s |"
    )
    print(
        f"\nDynamic Router Match (`/bench/items/42`): "
        f"Python Trie `{py_router_rps:,.0f} lookups/s` "
        f"vs Rust `matchit` `{rs_router_rps:,.0f} lookups/s`\n"
    )


def main() -> int:
    """Parse flags and run the Python vs Rust benchmark."""
    parser = argparse.ArgumentParser(description="Aether Python vs Rust benchmark")
    parser.add_argument("--iterations", type=int, default=2000)
    args = parser.parse_args()
    asyncio.run(main_async(args.iterations))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
