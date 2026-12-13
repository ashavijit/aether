# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Test runner command for ``aether test``."""

from __future__ import annotations

import importlib.util
import subprocess
import sys


def run_test(
    *,
    test_dir: str = "tests",
    with_coverage: bool = False,
    fail_under: int = 90,
) -> int:
    """Run ``unittest`` discovery, optionally with branch coverage."""
    if with_coverage:
        if importlib.util.find_spec("coverage") is None:
            raise RuntimeError("Install 'coverage' to use 'aether test --coverage'")
        run_code = subprocess.run(
            [
                sys.executable,
                "-m",
                "coverage",
                "run",
                "--branch",
                "--source=packages",
                "-m",
                "unittest",
                "discover",
                "-s",
                test_dir,
                "-t",
                ".",
                "-v",
            ],
            check=False,
        ).returncode
        if run_code != 0:
            return run_code
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "coverage",
                "report",
                "--omit=*/tests/*,*/__pycache__/*",
                f"--fail-under={fail_under}",
            ],
            check=False,
        ).returncode

    return subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            test_dir,
            "-t",
            ".",
            "-v",
        ],
        check=False,
    ).returncode


__all__ = ["run_test"]
