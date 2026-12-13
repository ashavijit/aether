# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Lightweight startup and HTTP dispatch benchmark for Aether."""

from __future__ import annotations

import argparse
import asyncio
import time

from aether import Application, Injectable, Module
from aether_http import Controller, Get
from aether_testing import TestApplication


@Injectable()
class _BenchService:
    """Simple service for DI and HTTP benchmark."""

    def ping(self) -> dict[str, str]:
        """Return a static payload."""
        return {"status": "ok"}


@Controller("/bench")
class _BenchController:
    """Controller used for HTTP dispatch timing."""

    def __init__(self, service: _BenchService) -> None:
        """Inject the benchmark service."""
        self._service = service

    @Get("/ping")
    async def ping(self) -> dict[str, str]:
        """Handle benchmark ping requests."""
        return self._service.ping()


@Module(controllers=[_BenchController], providers=[_BenchService])
class _BenchModule:
    """Root module for benchmark runs."""


async def run_benchmark(iterations: int) -> None:
    """Measure application startup and ``iterations`` HTTP GET dispatches."""
    start_t0 = time.perf_counter()
    app = Application.create(_BenchModule, title="Bench")
    await app.start()
    startup_ms = (time.perf_counter() - start_t0) * 1000.0
    await app.close()

    async with TestApplication(_BenchModule) as test_app:
        client = test_app.create_http_client()
        http_t0 = time.perf_counter()
        for _ in range(iterations):
            res = await client.get("/bench/ping")
            if res.status_code != 200:
                raise RuntimeError(f"Unexpected status {res.status_code}")
        elapsed_s = time.perf_counter() - http_t0

    rps = iterations / elapsed_s if elapsed_s > 0 else 0.0
    print(f"Startup: {startup_ms:.2f} ms | {iterations} HTTP reqs: {rps:.0f} req/s")


def main() -> int:
    """Parse CLI flags and run the Aether benchmark."""
    parser = argparse.ArgumentParser(description="Aether DI & HTTP benchmark")
    parser.add_argument("--smoke", action="store_true", help="Run 50 iterations")
    parser.add_argument("--iterations", type=int, default=500)
    args = parser.parse_args()
    iterations = 50 if args.smoke else args.iterations
    asyncio.run(run_benchmark(iterations))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
