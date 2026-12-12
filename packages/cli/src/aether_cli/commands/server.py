# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""ASGI server runner for ``aether dev`` and ``aether start``."""

from __future__ import annotations

import importlib.util
import subprocess
import sys

from aether_config import ProjectConfig

from aether_cli.commands.config_check import validate_config


def run_server(config: ProjectConfig, *, development: bool) -> int:
    """Launch Uvicorn for the configured ASGI application target."""
    validate_config(config)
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


__all__ = ["run_server"]
