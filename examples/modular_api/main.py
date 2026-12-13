# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""ASGI entry point for the modular users CRUD example."""

from __future__ import annotations

from aether import Application
from aether_http import (
    ASGIAdapter,
    CompressionMiddleware,
    CORSMiddleware,
    LoggingMiddleware,
    RequestIdMiddleware,
)

from examples.modular_api.app_module import AppModule
from examples.modular_api.common.config_module import load_app_settings
from examples.modular_api.common.pipeline import RequestLoggingMiddleware


def create_app() -> ASGIAdapter:
    """Create an ASGI app configured from ``settings.json`` and middleware."""
    settings = load_app_settings()
    application = Application.create(
        AppModule,
        title=settings.app_name,
        version=settings.api_version,
    )
    adapter = ASGIAdapter(application)
    adapter.use(RequestIdMiddleware())
    adapter.use(LoggingMiddleware())
    adapter.use(CORSMiddleware(allow_origins=("*",)))
    adapter.use(CompressionMiddleware(minimum_size=256))
    adapter.use(RequestLoggingMiddleware)
    return adapter


app = create_app()
