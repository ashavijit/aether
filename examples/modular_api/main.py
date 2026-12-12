# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""ASGI entry point for the modular users CRUD example."""

from __future__ import annotations

from aether import Application
from aether_http import ASGIAdapter

from examples.modular_api.app_module import AppModule


def create_app() -> ASGIAdapter:
    """Create an ASGI app with a fresh module graph and in-memory user store."""
    application = Application.create(
        AppModule,
        title="Aether Users API",
        version="1.0.0",
    )
    return ASGIAdapter(application)


app = create_app()
