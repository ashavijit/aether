# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Type stubs for the compiled Rust ``_aether_native`` extension module."""

from __future__ import annotations

class NativeRouter:
    """Rust ``matchit`` radix router."""

    def __init__(self) -> None: ...
    def add_route(self, method: str, path: str, route_id: int) -> None: ...
    def match_route(
        self, method: str, path: str
    ) -> tuple[int, dict[str, str]] | None: ...

class NativeReplySender:
    """One-shot reply channel from Python asyncio back to Hyper."""

    def send(
        self,
        status: int,
        headers: list[tuple[bytes, bytes]],
        body: bytes,
    ) -> None: ...

class NativeHttpServer:
    """Tokio + Hyper HTTP/1.1 keep-alive server with batched GIL sync worker."""

    def __init__(self) -> None: ...
    @property
    def bound_port(self) -> int: ...
    def add_static_route(
        self,
        method: str,
        path: str,
        status: int,
        body: bytes,
        content_type: str,
    ) -> None: ...
    def add_dynamic_route(
        self,
        method: str,
        path: str,
        route_id: int,
        needs_query: bool = True,
        needs_headers: bool = True,
        needs_body: bool = True,
    ) -> None: ...
    def start(
        self,
        host: str,
        port: int,
        call_soon_threadsafe: object,
        py_dispatch: object,
    ) -> int: ...
    def start_sync(
        self,
        host: str,
        port: int,
        py_sync_dispatch: object,
    ) -> int: ...
    def stop(self) -> None: ...
