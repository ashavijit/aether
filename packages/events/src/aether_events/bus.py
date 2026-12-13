# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""In-process async event bus and request-response microservice patterns."""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar, cast

from aether_core import DynamicModule, Module
from aether_di import Provider

HandlerT = TypeVar("HandlerT", bound=Callable[..., object])

_EVENT_ATTR = "__aether_event_pattern__"
_MESSAGE_ATTR = "__aether_message_pattern__"

type EventListener = Callable[[object], Awaitable[None] | None]
type MessageHandler = Callable[[object], Awaitable[object] | object]


def OnEvent(event_name: str) -> Callable[[HandlerT], HandlerT]:
    """Subscribe a handler method or function to an in-process event name."""

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _EVENT_ATTR, event_name)
        return handler

    return decorate


def MessagePattern(topic: str) -> Callable[[HandlerT], HandlerT]:
    """Bind a handler method to a request-response microservice message topic."""

    def decorate(handler: HandlerT) -> HandlerT:
        setattr(handler, _MESSAGE_ATTR, topic)
        return handler

    return decorate


@dataclass(frozen=True, slots=True)
class EventSubscription:
    """Registered listener entry for a named event."""

    event_name: str
    listener: EventListener


class EventBus:
    """In-process asynchronous event bus with deterministic delivery."""

    def __init__(self) -> None:
        """Initialize an empty event listener registry."""
        self._listeners: dict[str, list[EventListener]] = {}

    def subscribe(self, event_name: str, listener: EventListener) -> None:
        """Register ``listener`` for ``event_name``."""
        self._listeners.setdefault(event_name, []).append(listener)

    def register_handlers(self, instance: object) -> None:
        """Register all ``@OnEvent`` methods declared on ``instance``."""
        for attr_name in dir(instance):
            if attr_name.startswith("_"):
                continue
            member = getattr(instance, attr_name, None)
            if not callable(member):
                continue
            event_name = getattr(member, _EVENT_ATTR, None)
            if isinstance(event_name, str):
                self.subscribe(event_name, cast(EventListener, member))

    async def publish(self, event_name: str, payload: object = None) -> None:
        """Deliver ``payload`` to all listeners registered for ``event_name``."""
        errors: list[Exception] = []
        for listener in tuple(self._listeners.get(event_name, ())):
            try:
                result = listener(payload)
                if inspect.isawaitable(result):
                    await result
            except Exception as error:
                errors.append(error)
        if errors:
            raise ExceptionGroup(f"Event handlers for {event_name!r} failed", errors)

    async def on_module_destroy(self) -> None:
        """Clear all listeners during application shutdown."""
        self._listeners.clear()


class MessageBus:
    """In-process request-response RPC bus for ``@MessagePattern`` handlers."""

    def __init__(self) -> None:
        """Initialize an empty topic handler map."""
        self._handlers: dict[str, MessageHandler] = {}

    def register(self, topic: str, handler: MessageHandler) -> None:
        """Register a single handler for ``topic``."""
        if topic in self._handlers:
            raise ValueError(f"Duplicate @MessagePattern handler for {topic!r}")
        self._handlers[topic] = handler

    def register_handlers(self, instance: object) -> None:
        """Register all ``@MessagePattern`` methods declared on ``instance``."""
        for attr_name in dir(instance):
            if attr_name.startswith("_"):
                continue
            member = getattr(instance, attr_name, None)
            if not callable(member):
                continue
            topic = getattr(member, _MESSAGE_ATTR, None)
            if isinstance(topic, str):
                self.register(topic, member)

    async def send(self, topic: str, payload: object = None) -> object:
        """Send a request to ``topic`` and await its response."""
        handler = self._handlers.get(topic)
        if handler is None:
            raise LookupError(f"No @MessagePattern handler registered for {topic!r}")
        result = handler(payload)
        if inspect.isawaitable(result):
            return await result
        return result

    async def on_module_destroy(self) -> None:
        """Clear registered message handlers on shutdown."""
        self._handlers.clear()


@Module(
    providers=[EventBus, MessageBus],
    exports=[EventBus, MessageBus],
    global_module=True,
)
class EventsModule:
    """Provide ``EventBus`` and ``MessageBus`` globally or via ``for_root``."""

    @classmethod
    def for_root(
        cls,
        *,
        listeners: Sequence[type] = (),
        global_module: bool = True,
    ) -> DynamicModule:
        """Configure ``EventsModule`` dynamically with auto-registered listeners."""
        providers: list[object] = list(listeners)
        if listeners:

            def _make_registrar(
                event_bus: EventBus,
                message_bus: MessageBus,
                *instances: object,
            ) -> object:
                for instance in instances:
                    event_bus.register_handlers(instance)
                    message_bus.register_handlers(instance)
                return object()

            providers.append(
                Provider(
                    provide=object(),
                    use_factory=_make_registrar,
                    inject=(EventBus, MessageBus, *listeners),
                )
            )
        return DynamicModule(
            module=cls,
            providers=tuple(providers),
            exports=tuple(listeners),
            global_module=global_module,
        )


__all__ = [
    "EventBus",
    "EventSubscription",
    "EventsModule",
    "MessageBus",
    "MessagePattern",
    "OnEvent",
]
