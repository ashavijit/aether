# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Typed settings loading for Aether applications."""

from __future__ import annotations

__version__ = "0.1.0"

from aether_config.project import ProjectConfig, ServerSettings
from aether_config.settings import Settings, SettingsT, load_settings

__all__ = [
    "ProjectConfig",
    "ServerSettings",
    "Settings",
    "SettingsT",
    "__version__",
    "load_settings",
]
