# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Optional Rust-accelerated HTTP server and Radix router for Aether."""

from __future__ import annotations

__version__ = "0.1.1"

from aether_native._aether_native import (
    NativeHttpServer,
    NativeReplySender,
    NativeRouter,
)

__all__ = [
    "__version__",
    "NativeHttpServer",
    "NativeReplySender",
    "NativeRouter",
]
