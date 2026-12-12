# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Configuration validation command for Aether projects."""

from __future__ import annotations

from pathlib import Path

from aether_config import ProjectConfig

CLI_VERSION = "0.1.0"
DEFAULT_CONFIG_FILE = "aether.config.json"


def validate_config(config: ProjectConfig) -> None:
    """Validate project configuration fields and server bounds."""
    if config._version != CLI_VERSION:
        raise ValueError(
            f"Unsupported config version {config._version!r}; expected {CLI_VERSION!r}"
        )
    if not 1 <= config.server.port <= 65535:
        raise ValueError("server.port must be between 1 and 65535")
    if config.server.workers < 1:
        raise ValueError("server.workers must be at least 1")
    if config.environment not in {"development", "test", "production"}:
        raise ValueError("environment must be development, test, or production")
    if ":" not in config.application:
        raise ValueError("application must use the 'python_module:object' form")
    if not config.server.host:
        raise ValueError("server.host must not be empty")


def run_config_check(config_path: Path, config: ProjectConfig) -> int:
    """Validate project configuration and print a confirmation message."""
    validate_config(config)
    print(f"Configuration is valid: {config_path}")
    return 0


__all__ = [
    "CLI_VERSION",
    "DEFAULT_CONFIG_FILE",
    "run_config_check",
    "validate_config",
]
