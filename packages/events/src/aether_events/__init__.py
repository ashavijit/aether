# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""In-process async events and microservice message patterns for Aether."""

from __future__ import annotations

__version__ = "0.1.1"

from aether_events.bus import (
    EventBus,
    EventsModule,
    EventSubscription,
    MessageBus,
    MessagePattern,
    OnEvent,
)
from aether_events.transports import (
    ClientProxy,
    ClientRegistration,
    ClientsModule,
    EventPattern,
    InMemoryClientProxy,
    TcpClientProxy,
    TcpServer,
    Transport,
)

__all__ = [
    "__version__",
    "ClientProxy",
    "ClientRegistration",
    "ClientsModule",
    "EventBus",
    "EventPattern",
    "EventSubscription",
    "EventsModule",
    "InMemoryClientProxy",
    "MessageBus",
    "MessagePattern",
    "OnEvent",
    "TcpClientProxy",
    "TcpServer",
    "Transport",
]
