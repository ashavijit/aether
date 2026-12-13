# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""ASGI server runner for ``aether dev`` and ``aether start``."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import subprocess
import sys

from aether_config import ProjectConfig

from aether_cli.commands.config_check import validate_config


def run_server(
    config: ProjectConfig,
    *,
    development: bool,
    engine: str = "uvicorn",
) -> int:
    """Launch Uvicorn or Aether's native HTTP/1.1 server for the ASGI target."""
    validate_config(config)
    if engine in {"native", "rust"}:
        return _run_native(config, use_rust=engine == "rust")
    if importlib.util.find_spec("uvicorn") is None:
        raise RuntimeError(
            "Uvicorn is required for 'aether dev/start'; install aether[server]"
        )
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        config.application,
        "--host",
        config.server.host,
        "--port",
        str(config.server.port),
    ]
    if development:
        command.append("--reload")
    elif config.server.workers > 1:
        command.extend(("--workers", str(config.server.workers)))
    try:
        return subprocess.run(command, check=False).returncode
    except FileNotFoundError as error:
        raise RuntimeError(
            "Uvicorn is required for 'aether dev/start'; install aether[server]"
        ) from error


def _run_native(config: ProjectConfig, *, use_rust: bool = False) -> int:
    from aether_http import ASGIAdapter, serve_http, serve_rust_http

    module_name, separator, attribute_name = config.application.partition(":")
    if not separator or not module_name or not attribute_name:
        raise ValueError("application must use the 'python_module:object' form")
    module = importlib.import_module(module_name)
    target: object = module
    for part in attribute_name.split("."):
        target = getattr(target, part)
    if not isinstance(target, ASGIAdapter):
        raise TypeError("Native server engine requires an ASGIAdapter entrypoint")
    runner = serve_rust_http if use_rust else serve_http
    try:
        asyncio.run(runner(target, host=config.server.host, port=config.server.port))
    except KeyboardInterrupt:
        return 0
    return 0


__all__ = ["run_server"]
