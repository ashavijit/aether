# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Command handlers for the Aether CLI."""

from __future__ import annotations

from aether_cli.commands.build import run_build
from aether_cli.commands.config_check import (
    CLI_VERSION,
    DEFAULT_CONFIG_FILE,
    run_config_check,
    validate_config,
)
from aether_cli.commands.doctor import run_doctor
from aether_cli.commands.generate import generate_component
from aether_cli.commands.info import run_info
from aether_cli.commands.inspect import run_inspect
from aether_cli.commands.install import run_install
from aether_cli.commands.lock import check_lock, lock_path, write_lock
from aether_cli.commands.new import new_project
from aether_cli.commands.prod import run_prod
from aether_cli.commands.repl import run_repl
from aether_cli.commands.server import run_server
from aether_cli.commands.test import run_test

__all__ = [
    "CLI_VERSION",
    "DEFAULT_CONFIG_FILE",
    "check_lock",
    "generate_component",
    "lock_path",
    "new_project",
    "run_build",
    "run_config_check",
    "run_doctor",
    "run_info",
    "run_inspect",
    "run_install",
    "run_prod",
    "run_repl",
    "run_server",
    "run_test",
    "validate_config",
    "write_lock",
]
