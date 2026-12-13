# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Example Aether application served with the Rust Tokio/Hyper/Matchit engine."""

from __future__ import annotations

import asyncio
import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from aether import Application, Injectable, Module
from aether_config import ProjectConfig, load_and_verify_project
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


@dataclass(frozen=True, slots=True)
class OrderInput:
    """Validated JSON payload for creating an order."""

    sku: str
    quantity: int = 1


@Injectable()
class OrderService:
    """In-memory order service injected into the HTTP controller."""

    def __init__(self) -> None:
        """Initialize an empty order store."""
        self._orders: list[dict[str, object]] = []

    def list_orders(self, limit: int) -> list[dict[str, object]]:
        """Return up to ``limit`` recorded orders."""
        return self._orders[:limit]

    def get_order(self, order_id: int) -> dict[str, object] | None:
        """Look up one order by 1-based ID."""
        if 1 <= order_id <= len(self._orders):
            return self._orders[order_id - 1]
        return None

    def create_order(self, payload: OrderInput) -> dict[str, object]:
        """Store and return a new order record."""
        record: dict[str, object] = {
            "id": len(self._orders) + 1,
            "sku": payload.sku,
            "quantity": payload.quantity,
        }
        self._orders.append(record)
        return record


@Controller("/orders")
class OrdersController:
    """Controller served through RustHttpServer or AetherHttpServer."""

    def __init__(self, service: OrderService) -> None:
        """Inject ``OrderService`` via Aether DI."""
        self._service = service

    @Get("/")
    async def list_orders(
        self, limit: Annotated[int, Query()] = 20
    ) -> list[dict[str, object]]:
        """List recent orders."""
        return self._service.list_orders(limit)

    @Get("/{order_id}")
    async def get_order(self, order_id: Annotated[int, Param()]) -> dict[str, object]:
        """Fetch one order by ID."""
        found = self._service.get_order(order_id)
        return found if found is not None else {"error": "not_found"}

    @Post("/")
    async def create_order(
        self, payload: Annotated[OrderInput, Body()]
    ) -> dict[str, object]:
        """Create a new order with validated dataclass input."""
        return self._service.create_order(payload)


@Module(controllers=[OrdersController], providers=[OrderService])
class RustNativeApiModule:
    """Root module for the Rust-native example API."""


def load_project_manifest() -> ProjectConfig:
    """Load ``aether.config.json`` and verify ``aether.lock`` for this backend."""
    return load_and_verify_project(Path(__file__).with_name("aether.config.json"))


def create_app() -> ASGIAdapter:
    """Construct the ASGIAdapter using validated project config and lock."""
    project = load_project_manifest()
    return ASGIAdapter(
        Application(
            RustNativeApiModule,
            title=f"Rust Native Orders API ({project.environment})",
        ),
        title=f"Rust Native Orders API ({project.environment})",
    )


app = create_app()


async def run_example(
    *, host: str | None = None, port: int | None = None, use_rust: bool = True
) -> None:
    """Start the example server using ``RustHttpServer`` or pure-Python fallback."""
    project = load_project_manifest()
    bind_host = host if host is not None else project.server.host
    bind_port = port if port is not None else project.server.port
    adapter = create_app()
    has_rust = importlib.util.find_spec("aether_native") is not None
    server: RustHttpServer | AetherHttpServer
    if use_rust and has_rust:
        server = RustHttpServer(adapter, host=bind_host, port=bind_port)
    else:
        server = AetherHttpServer(adapter, host=bind_host, port=bind_port)
    await server.start()
    print(
        f"Serving on http://{bind_host}:{server.bound_port} ({type(server).__name__})"
    )
    stop_event = asyncio.Event()
    try:
        await stop_event.wait()
    finally:
        await server.close()


if __name__ == "__main__":
    try:
        asyncio.run(run_example())
    except KeyboardInterrupt:
        pass
