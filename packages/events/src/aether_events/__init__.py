# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""In-process async events and microservice message patterns for Aether."""

from __future__ import annotations

__version__ = "0.1.0"

from aether_events.bus import (
    EventBus,
    EventsModule,
    EventSubscription,
    MessageBus,
    MessagePattern,
    OnEvent,
)

__all__ = [
    "__version__",
    "EventBus",
    "EventSubscription",
    "EventsModule",
    "MessageBus",
    "MessagePattern",
    "OnEvent",
]
