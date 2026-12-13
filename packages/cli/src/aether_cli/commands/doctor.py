# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Project health and environment diagnostic command for ``aether doctor``."""

from __future__ import annotations

import importlib
import importlib.util
import shutil
import sys
from pathlib import Path

from aether_config import ProjectConfig
from aether_core import build_module_graph

from aether_cli.commands.config_check import validate_config
from aether_cli.commands.lock import check_lock, lock_path


def run_doctor(config_path: Path) -> int:
    """Verify Python runtime, tooling, config, lock, and module graph."""
    ok = True
    py_ver = sys.version.split()[0]
    print(f"[ok] Python {py_ver}")

    for tool in ("uv", "ruff", "mypy"):
        status = "ok" if shutil.which(tool) else "missing"
        print(f"[{status}] {tool}")

    for pkg in ("uvicorn", "coverage"):
        status = "ok" if importlib.util.find_spec(pkg) else "missing"
        print(f"[{status}] {pkg}")

    if not config_path.is_file():
        print(f"[warn] No {config_path} found")
        return 0

    try:
        config = ProjectConfig.load(file=config_path, env_prefix="AETHER")
        validate_config(config)
        print(f"[ok] Config valid: {config_path}")
    except ValueError as error:
        print(f"[fail] Config invalid: {error}")
        return 1

    if config.environment == "production" or lock_path(config_path).is_file():
        try:
            check_lock(config_path, config)
            print(f"[ok] Lock valid: {lock_path(config_path)}")
        except ValueError as error:
            print(f"[fail] Lock check failed: {error}")
            ok = False

    module_name, sep, attr_name = config.application.partition(":")
    if sep and module_name and attr_name:
        try:
            mod = importlib.import_module(module_name)
            target = getattr(mod, attr_name)
            target = getattr(target, "application", target)
            root_module = getattr(target, "root_module", target)
            if isinstance(root_module, type):
                graph = build_module_graph(root_module)
                print(f"[ok] Module graph valid ({len(graph.modules)} modules)")
        except Exception as error:
            print(f"[fail] Application load failed: {error}")
            ok = False

    return 0 if ok else 1


__all__ = ["run_doctor"]
