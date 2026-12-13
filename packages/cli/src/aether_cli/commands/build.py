# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Distribution build command for ``aether build``."""

from __future__ import annotations

import shutil
import subprocess
import tomllib
from pathlib import Path

from aether_config import ProjectConfig

from aether_cli.commands.config_check import validate_config


def run_build(config_path: Path) -> int:
    """Validate project config and build workspace or package distributions."""
    if config_path.is_file():
        config = ProjectConfig.load(file=config_path, env_prefix="AETHER")
        validate_config(config)

    uv_executable = shutil.which("uv")
    if uv_executable is None:
        raise RuntimeError("uv is required for 'aether build'")

    project_file = config_path.parent / "pyproject.toml"
    workspace = False
    if project_file.is_file():
        project = tomllib.loads(project_file.read_text(encoding="utf-8"))
        workspace = "workspace" in project.get("tool", {}).get("uv", {})

    command = [uv_executable, "build"]
    if workspace:
        command.append("--all-packages")
    return subprocess.run(command, cwd=config_path.parent, check=False).returncode


__all__ = ["run_build"]
