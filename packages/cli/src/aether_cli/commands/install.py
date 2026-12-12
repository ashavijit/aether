# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Locked workspace and production lock installation commands."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from aether_cli.commands.lock import lock_path


def run_install(config_path: Path, *, from_lock: bool = False) -> int:
    """Install exact locked dependencies from ``uv.lock`` or ``aether.lock``."""
    if from_lock:
        return _install_from_aether_lock(config_path)

    executable = shutil.which("uv")
    if executable is None:
        raise RuntimeError("uv is required to install locked packages")
    project_file = config_path.parent / "pyproject.toml"
    try:
        project = tomllib.loads(project_file.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"Cannot read project metadata at {project_file}") from error
    workspace = "workspace" in project.get("tool", {}).get("uv", {})
    command = [executable, "sync"]
    if workspace:
        command.append("--all-packages")
    command.extend(("--all-extras", "--locked"))
    result = subprocess.run(
        command,
        cwd=config_path.parent,
        check=False,
    )
    return result.returncode


def _install_from_aether_lock(config_path: Path) -> int:
    target_lock = lock_path(config_path)
    lock_data = json.loads(target_lock.read_text(encoding="utf-8"))
    packages = lock_data.get("packages", [])
    pins = [
        f"{pkg['name']}=={pkg['version']}"
        for pkg in packages
        if isinstance(pkg, dict)
        and isinstance(pkg.get("source"), dict)
        and pkg["source"].get("type") == "registry"
    ]
    if not pins:
        return 0
    uv_executable = shutil.which("uv")
    if uv_executable is not None:
        command = [uv_executable, "pip", "install", "--no-deps", *pins]
    else:
        command = [sys.executable, "-m", "pip", "install", "--no-deps", *pins]
    result = subprocess.run(command, cwd=config_path.parent, check=False)
    return result.returncode


__all__ = ["run_install"]
