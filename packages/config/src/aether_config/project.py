# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Typed schema for the Aether CLI project manifest."""

from __future__ import annotations

from dataclasses import dataclass

from aether_config.settings import Settings


@dataclass(frozen=True, slots=True)
class ServerSettings:
    """ASGI server bind options used by development and production commands."""

    host: str = "127.0.0.1"
    port: int = 8000
    workers: int = 1


@dataclass(frozen=True, slots=True)
class ProjectConfig(Settings):
    """Project manifest settings for the ASGI import target and server."""

    _copyright: str = "Copyright (c) 2026 Aether contributors."
    _version: str = "0.1.0"
    application: str = ""
    environment: str = "development"
    server: ServerSettings = ServerSettings()


__all__ = ["ProjectConfig", "ServerSettings"]
