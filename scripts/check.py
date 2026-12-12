# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Local quality check runner for formatting, linting, typing, and tests."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_PATHS = [
    str(ROOT / "packages" / name / "src")
    for name in (
        "aether",
        "core",
        "di",
        "http",
        "config",
        "cli",
        "testing",
        "events",
        "jobs",
        "integrations/database",
        "integrations/redis",
    )
]


def _run(command: list[str], *, env: dict[str, str] | None = None) -> int:
    print(f"==> {' '.join(command)}")
    return subprocess.run(command, cwd=ROOT, env=env, check=False).returncode


def main() -> int:
    """Run available format, lint, type, and test checks."""
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([*PACKAGE_PATHS, str(ROOT)])

    for tool, args in (
        ("ruff", ["format", "--check", "packages", "tests", "examples", "scripts"]),
        ("ruff", ["check", "packages", "tests", "examples", "scripts"]),
        ("mypy", []),
    ):
        executable = shutil.which(tool)
        if executable is None:
            print(f"Skipping {tool}: executable not found in PATH")
            continue
        code = _run([executable, *args], env=env)
        if code != 0:
            return code

    return _run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"],
        env=env,
    )


if __name__ == "__main__":
    raise SystemExit(main())
