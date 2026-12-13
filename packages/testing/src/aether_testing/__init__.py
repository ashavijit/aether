# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Application and HTTP end-to-end test support for Aether."""

from __future__ import annotations

__version__ = "0.1.2"

from aether_testing.application import TestApplication
from aether_testing.http import (
    ASGIApp,
    TestHttpClient,
    TestResponse,
    TestWebSocketSession,
)

__all__ = [
    "__version__",
    "ASGIApp",
    "TestApplication",
    "TestHttpClient",
    "TestResponse",
    "TestWebSocketSession",
]
