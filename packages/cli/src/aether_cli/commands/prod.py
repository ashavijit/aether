# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Production manifest and lock generation command for ``aether prod``."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from aether_config import ProjectConfig
from aether_cli.commands.config_check import CLI_VERSION, validate_config
from aether_cli.commands.lock import lock_path, write_lock


def run_prod(
    config_path: Path,
    *,
    application: str | None = None,
    host: str | None = None,
    port: int | None = None,
    workers: int | None = None,
) -> int:
    """Write a production ``aether.config.json`` and generate ``aether.lock``."""
    raw: dict[str, object] = {}
    if config_path.is_file():
        loaded = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"{config_path} must contain a JSON object")
        raw = dict(loaded)

    app_target = application or raw.get("application")
    if not isinstance(app_target, str) or not app_target:
        raise ValueError("Set --app or 'application' in aether.config.json")

    raw_server = raw.get("server")
    server: dict[str, object] = (
        dict(raw_server) if isinstance(raw_server, dict) else {}
    )
    if host is not None:
        server["host"] = host
    else:
        server.setdefault("host", "0.0.0.0")
    if port is not None:
        server["port"] = port
    else:
        server.setdefault("port", 8000)
    if workers is not None:
        server["workers"] = workers
    else:
        server.setdefault("workers", 1)

    manifest: dict[str, object] = {
        "_copyright": "Copyright (c) 2026 Aether contributors.",
        "_version": CLI_VERSION,
        "application": app_target,
        "environment": "production",
        "server": server,
    }
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    config = ProjectConfig.load(file=config_path, env_prefix="AETHER")
    validate_config(config)

    uv_lock = config_path.with_name("uv.lock")
    if not uv_lock.is_file():
        uv_executable = shutil.which("uv")
        if uv_executable is None:
            raise ValueError(
                f"Resolved uv.lock is missing at {uv_lock}; run 'uv lock' first"
            )
        result = subprocess.run(
            [uv_executable, "lock"],
            cwd=config_path.parent,
            check=False,
        )
        if result.returncode != 0:
            return result.returncode

    write_lock(config_path)
    print(f"Wrote {config_path}")
    print(f"Wrote {lock_path(config_path)}")
    return 0


__all__ = ["run_prod"]
