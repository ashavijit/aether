# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Typed settings loading for Aether applications."""

from __future__ import annotations

__version__ = "0.1.0"

from aether_config.project import (
    ProjectConfig,
    ServerSettings,
    load_and_verify_project,
    verify_project_lock,
)
from aether_config.settings import Settings, load_settings

__all__ = [
    "ProjectConfig",
    "ServerSettings",
    "Settings",
    "__version__",
    "load_and_verify_project",
    "load_settings",
    "verify_project_lock",
]
