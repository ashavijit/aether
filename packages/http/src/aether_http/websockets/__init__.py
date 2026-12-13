# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""WebSocket gateway decorators, session wrapper, and ASGI dispatcher."""

from __future__ import annotations

import json as json_lib
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T", bound=type)
HandlerT = TypeVar("HandlerT", bound=Callable[..., object])

_WS_GATEWAY_ATTR = "__aether_ws_gateway__"
_WS_EVENT_ATTR = "__aether_ws_event__"

type WSMessage = dict[str, object]
type WSReceive = Callable[[], Awaitable[WSMessage]]
type WSSend = Callable[[WSMessage], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class WebSocketGatewayMetadata:
    """Path metadata attached to a WebSocket gateway class."""

    path: str


@dataclass(frozen=True, slots=True)
class WebSocketRoute:
    """Compiled WebSocket gateway and its message handlers."""

    path: str
    module: type
    gateway: type
    handlers: dict[str, str]
    connect_handler: str | None = None


def WebSocketGateway(path: str = "/ws") -> Callable[[T], T]:
    """Declare a WebSocket gateway controller and its mount path.

    Args:
        path: WebSocket endpoint path (for example ``"/ws"``).

    Returns:
        Class decorator attaching ``WebSocketGatewayMetadata``.
    """
    normalized = "/" + path.strip("/") if path and path != "/" else "/"
    metadata = WebSocketGatewayMetadata(path=normalized)

    def decorate(gateway_class: T) -> T:
        setattr(gateway_class, _WS_GATEWAY_ATTR, metadata)
        return gateway_class

    return decorate


def SubscribeMessage(event: str) -> Callable[[HandlerT], HandlerT]:
    """Bind a gateway method to an incoming JSON ``event`` name.

    Args:
        event: Event key matched against ``{"event": ..., "data": ...}`` frames.

    Returns:
        Method decorator attaching the subscribed event name.
    """

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _WS_EVENT_ATTR, event)
        return handler

    return decorate


class WebSocketSession:
    """Async ASGI WebSocket connection wrapper."""

    def __init__(
        self,
        scope: dict[str, object],
        receive: WSReceive,
        send: WSSend,
        *,
        room_manager: WebSocketRoomManager | None = None,
    ) -> None:
        """Wrap ASGI WebSocket ``scope``, ``receive``, and ``send``."""
        self.scope = scope
        self._receive = receive
        self._send = send
        self._room_manager = room_manager
        self.rooms: set[str] = set()
        self.accepted = False
        self.closed = False

    def join(self, room: str) -> None:
        """Add this session to ``room`` (and register with room manager if present)."""
        self.rooms.add(room)
        if self._room_manager is not None:
            self._room_manager.join(room, self)

    def leave(self, room: str) -> None:
        """Remove this session from ``room``."""
        self.rooms.discard(room)
        if self._room_manager is not None:
            self._room_manager.leave(room, self)

    async def broadcast(self, room: str, data: object) -> int:
        """Broadcast JSON ``data`` to other sessions in ``room``."""
        if self._room_manager is None:
            return 0
        return await self._room_manager.broadcast(room, data, exclude=self)

    async def accept(self, subprotocol: str | None = None) -> None:
        """Accept the WebSocket handshake."""
        message: WSMessage = {"type": "websocket.accept"}
        if subprotocol is not None:
            message["subprotocol"] = subprotocol
        await self._send(message)
        self.accepted = True

    async def receive(self) -> WSMessage:
        """Receive the next raw ASGI WebSocket event."""
        return await self._receive()

    async def receive_text(self) -> str:
        """Receive one text frame from the client."""
        event = await self._receive()
        if event.get("type") == "websocket.disconnect":
            self.closed = True
            raise EOFError("WebSocket disconnected")
        return str(event.get("text", ""))

    async def receive_json(self) -> object:
        """Receive and parse one JSON text frame from the client."""
        return json_lib.loads(await self.receive_text())

    async def send_text(self, data: str) -> None:
        """Send a UTF-8 text frame to the client."""
        await self._send({"type": "websocket.send", "text": data})

    async def send_json(self, data: object) -> None:
        """Serialize ``data`` as JSON and send it as a text frame."""
        await self.send_text(json_lib.dumps(data))

    async def close(self, code: int = 1000) -> None:
        """Close the WebSocket connection with ``code``."""
        if not self.closed:
            await self._send({"type": "websocket.close", "code": code})
            self.closed = True


class WebSocketRoomManager:
    """In-memory room registry and broadcaster for ``WebSocketSession`` instances."""

    def __init__(self) -> None:
        """Initialize an empty room membership map."""
        self._rooms: dict[str, set[WebSocketSession]] = {}

    def join(self, room: str, session: WebSocketSession) -> None:
        """Add ``session`` to ``room``."""
        self._rooms.setdefault(room, set()).add(session)

    def leave(self, room: str, session: WebSocketSession) -> None:
        """Remove ``session`` from ``room``."""
        members = self._rooms.get(room)
        if members is not None:
            members.discard(session)
            if not members:
                del self._rooms[room]

    def leave_all(self, session: WebSocketSession) -> None:
        """Remove ``session`` from all rooms it joined."""
        for room in list(session.rooms):
            self.leave(room, session)
        session.rooms.clear()

    def members(self, room: str) -> tuple[WebSocketSession, ...]:
        """Return active sessions currently in ``room``."""
        return tuple(self._rooms.get(room, ()))

    async def broadcast(
        self,
        room: str,
        data: object,
        *,
        exclude: WebSocketSession | None = None,
    ) -> int:
        """Send JSON ``data`` to all sessions in ``room`` except ``exclude``."""
        sent = 0
        for member in list(self._rooms.get(room, ())):
            if member is exclude or member.closed:
                continue
            await member.send_json(data)
            sent += 1
        return sent


def collect_websocket_routes(
    modules: Sequence[type],
    metadata_lookup: Callable[[type], tuple[type, ...]],
) -> dict[str, WebSocketRoute]:
    """Compile WebSocket gateways declared in module controllers."""
    routes: dict[str, WebSocketRoute] = {}
    for module_class in modules:
        for controller_class in metadata_lookup(module_class):
            gateway_meta = getattr(controller_class, _WS_GATEWAY_ATTR, None)
            if not isinstance(gateway_meta, WebSocketGatewayMetadata):
                continue
            handlers: dict[str, str] = {}
            connect_handler: str | None = None
            for attr_name, member in controller_class.__dict__.items():
                if not callable(member):
                    continue
                event_name = getattr(member, _WS_EVENT_ATTR, None)
                if isinstance(event_name, str):
                    handlers[event_name] = attr_name
                elif attr_name == "on_connect":
                    connect_handler = attr_name
            routes[gateway_meta.path] = WebSocketRoute(
                path=gateway_meta.path,
                module=module_class,
                gateway=controller_class,
                handlers=handlers,
                connect_handler=connect_handler,
            )
    return routes


__all__ = [
    "SubscribeMessage",
    "WSMessage",
    "WSReceive",
    "WSSend",
    "WebSocketGateway",
    "WebSocketGatewayMetadata",
    "WebSocketRoomManager",
    "WebSocketRoute",
    "WebSocketSession",
    "collect_websocket_routes",
]
