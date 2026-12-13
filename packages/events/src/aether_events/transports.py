# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Pluggable microservice transports (InMemory and TCP) and ClientProxy."""

from __future__ import annotations

import asyncio
import inspect
import json
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from aether_core import (
    DynamicModule,
    Module,
    OnApplicationBootstrap,
    OnApplicationShutdown,
)
from aether_di import Provider

from aether_events.bus import EventBus, MessageBus

_EVENT_PATTERN_ATTR = "__aether_ms_event_pattern__"


class Transport(StrEnum):
    """Supported microservice transport protocols."""

    IN_MEMORY = "in_memory"
    TCP = "tcp"


def EventPattern[F: Callable[..., object]](pattern: str) -> Callable[[F], F]:
    """Declare a microservice fire-and-forget event pattern handler."""
    if not pattern.strip():
        raise ValueError("EventPattern requires a non-empty pattern")

    def decorate(func: F) -> F:
        setattr(func, _EVENT_PATTERN_ATTR, pattern)
        return func

    return decorate


class ClientProxy(Protocol):
    """Nest-style client interface for microservice request/reply and events."""

    async def send(self, pattern: str, payload: object = None) -> object:
        """Send a request-response message to ``pattern`` and await its reply."""
        ...

    async def emit(self, pattern: str, payload: object = None) -> None:
        """Emit a fire-and-forget event to ``pattern``."""
        ...

    async def close(self) -> None:
        """Release underlying transport connections."""
        ...


class InMemoryClientProxy:
    """In-process ``ClientProxy`` backed by ``MessageBus`` and ``EventBus``."""

    def __init__(
        self,
        message_bus: MessageBus | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        """Bind optional ``MessageBus`` and ``EventBus`` instances."""
        self.message_bus = message_bus or MessageBus()
        self.event_bus = event_bus or EventBus()

    async def send(self, pattern: str, payload: object = None) -> object:
        """Dispatch ``pattern`` via ``MessageBus.send``."""
        return await self.message_bus.send(pattern, payload)

    async def emit(self, pattern: str, payload: object = None) -> None:
        """Dispatch ``pattern`` via ``EventBus.publish``."""
        await self.event_bus.publish(pattern, payload)

    async def close(self) -> None:
        """No-op close for in-memory proxy."""
        return None


class TcpServer(OnApplicationBootstrap, OnApplicationShutdown):
    """Async newline-delimited JSON TCP microservice server."""

    def __init__(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        message_bus: MessageBus | None = None,
        event_bus: EventBus | None = None,
    ) -> None:
        """Configure bind host/port and message/event buses."""
        self.host = host
        self.port = port
        self.message_bus = message_bus or MessageBus()
        self.event_bus = event_bus or EventBus()
        self._server: asyncio.Server | None = None

    def register_handler_object(self, instance: object) -> None:
        """Register ``@MessagePattern`` and ``@EventPattern`` methods."""
        self.message_bus.register_handlers(instance)
        for name, _ in inspect.getmembers(type(instance), predicate=inspect.isfunction):
            bound = getattr(instance, name)
            pattern = getattr(bound, _EVENT_PATTERN_ATTR, None)
            if isinstance(pattern, str):
                self.event_bus.subscribe(pattern, bound)

    @property
    def bound_port(self) -> int:
        """Return the actual bound TCP port (useful when ``port=0``)."""
        if self._server is None or not self._server.sockets:
            return self.port
        sockname = self._server.sockets[0].getsockname()
        return int(sockname[1])

    async def start(self) -> None:
        """Start listening for TCP microservice frames."""
        if self._server is not None:
            return
        self._server = await asyncio.start_server(
            self._handle_client, self.host, self.port
        )

    async def stop(self) -> None:
        """Stop the TCP server and close active listening sockets."""
        if self._server is None:
            return
        self._server.close()
        await self._server.wait_closed()
        self._server = None

    async def on_application_bootstrap(self) -> None:
        """Start the TCP server during application bootstrap."""
        await self.start()

    async def on_application_shutdown(self) -> None:
        """Shut down the TCP server during application shutdown."""
        await self.stop()

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            while True:
                raw_line = await reader.readline()
                if not raw_line:
                    break
                request = json.loads(raw_line.decode("utf-8"))
                kind = request.get("kind", "send")
                pattern = str(request.get("pattern", ""))
                payload = request.get("payload")
                try:
                    if kind == "emit":
                        await self.event_bus.publish(pattern, payload)
                        reply: dict[str, object] = {"ok": True, "result": None}
                    else:
                        result = await self.message_bus.send(pattern, payload)
                        reply = {"ok": True, "result": result}
                except Exception as error:
                    reply = {"ok": False, "error": str(error)}
                writer.write(json.dumps(reply).encode("utf-8") + b"\n")
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()


class TcpClientProxy:
    """Async TCP ``ClientProxy`` communicating with ``TcpServer``."""

    def __init__(self, host: str = "127.0.0.1", port: int = 8877) -> None:
        """Configure target TCP host and port."""
        self.host = host
        self.port = port

    async def send(self, pattern: str, payload: object = None) -> object:
        """Send a request-response JSON frame over TCP."""
        reply = await self._roundtrip(
            {"kind": "send", "pattern": pattern, "payload": payload}
        )
        if not reply.get("ok"):
            raise RuntimeError(str(reply.get("error", "Microservice error")))
        return reply.get("result")

    async def emit(self, pattern: str, payload: object = None) -> None:
        """Emit a fire-and-forget event JSON frame over TCP."""
        reply = await self._roundtrip(
            {"kind": "emit", "pattern": pattern, "payload": payload}
        )
        if not reply.get("ok"):
            raise RuntimeError(str(reply.get("error", "Microservice error")))

    async def close(self) -> None:
        """No-op close (each roundtrip closes its stream cleanly)."""
        return None

    async def _roundtrip(self, frame: dict[str, object]) -> dict[str, object]:
        reader, writer = await asyncio.open_connection(self.host, self.port)
        try:
            writer.write(json.dumps(frame).encode("utf-8") + b"\n")
            await writer.drain()
            raw = await reader.readline()
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise RuntimeError("Invalid microservice TCP response")
            return parsed
        finally:
            writer.close()
            await writer.wait_closed()


@dataclass(frozen=True, slots=True)
class ClientRegistration:
    """Configuration entry for ``ClientsModule.register(...)``."""

    token: object
    transport: Transport = Transport.IN_MEMORY
    host: str = "127.0.0.1"
    port: int = 8877


@Module()
class ClientsModule:
    """Dynamic module registering one or more microservice ``ClientProxy`` tokens."""

    @classmethod
    def register(cls, *clients: ClientRegistration) -> DynamicModule:
        """Register ``ClientProxy`` providers for the supplied client specs."""
        providers: list[Provider] = []
        exports: list[object] = []
        for spec in clients:
            if spec.transport is Transport.TCP:
                proxy: object = TcpClientProxy(host=spec.host, port=spec.port)
            else:
                proxy = InMemoryClientProxy()
            providers.append(Provider(provide=spec.token, use_value=proxy))
            exports.append(spec.token)
        return DynamicModule(
            module=cls,
            providers=tuple(providers),
            exports=tuple(exports),
        )


__all__ = [
    "ClientProxy",
    "ClientRegistration",
    "ClientsModule",
    "EventPattern",
    "InMemoryClientProxy",
    "TcpClientProxy",
    "TcpServer",
    "Transport",
]
