# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""System and package diagnostic command for ``aether info``."""

from __future__ import annotations

import platform
import sys

from aether_cli.commands.config_check import CLI_VERSION


def run_info() -> int:
    """Print Aether CLI, Python runtime, and platform details."""
    print(f"Aether CLI: {CLI_VERSION}")
    print(f"Python:     {sys.version.split()[0]}")
    print(f"Platform:   {platform.system()} {platform.release()}")
    return 0


__all__ = ["run_info"]
