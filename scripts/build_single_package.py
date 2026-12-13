# Copyright (c) 2026 Aether contributors.
# Version: 0.1.1
"""Build a single consolidated ``aether-framework`` wheel and sdist."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist"

PACKAGE_SOURCES: tuple[tuple[str, Path], ...] = (
    ("aether", ROOT / "packages/aether/src/aether"),
    ("aether_core", ROOT / "packages/core/src/aether_core"),
    ("aether_di", ROOT / "packages/di/src/aether_di"),
    ("aether_http", ROOT / "packages/http/src/aether_http"),
    ("aether_config", ROOT / "packages/config/src/aether_config"),
    ("aether_cli", ROOT / "packages/cli/src/aether_cli"),
    ("aether_testing", ROOT / "packages/testing/src/aether_testing"),
    ("aether_events", ROOT / "packages/events/src/aether_events"),
    ("aether_jobs", ROOT / "packages/jobs/src/aether_jobs"),
    ("aether_database", ROOT / "packages/integrations/database/src/aether_database"),
    ("aether_redis", ROOT / "packages/integrations/redis/src/aether_redis"),
)


def _read_version() -> str:
    """Read the canonical version from ``packages/aether/src/aether/__init__.py``."""
    init_file = ROOT / "packages/aether/src/aether/__init__.py"
    for line in init_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("__version__"):
            return line.split('"', 2)[1]
    raise ValueError(f"Could not find __version__ in {init_file}")


def _pyproject_toml(version: str) -> str:
    """Return the consolidated ``pyproject.toml`` content for ``aether-framework``."""
    return f"""[build-system]
requires = ["setuptools>=69"]
build-backend = "setuptools.build_meta"

[project]
name = "aether-framework"
version = "{version}"
description = "Modular, async-first Python application framework"
readme = "README.md"
requires-python = ">=3.12"
dependencies = []

[project.optional-dependencies]
http = []
server = ["uvicorn>=0.30"]
testing = []
config = []
cli = []
events = []
jobs = []
database = []
redis = []
all = ["uvicorn>=0.30"]

[project.scripts]
aether = "aether_cli:main"

[tool.setuptools.packages.find]
where = ["src"]

[tool.setuptools.package-data]
"*" = ["py.typed"]
"""


def build() -> int:
    """Stage all pure-Python packages and build one wheel + sdist into ``dist/``."""
    version = _read_version()
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="aether-build-") as tmp:
        stage = Path(tmp)
        src_dir = stage / "src"
        src_dir.mkdir()

        for name, source in PACKAGE_SOURCES:
            shutil.copytree(
                source,
                src_dir / name,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )

        (stage / "pyproject.toml").write_text(
            _pyproject_toml(version), encoding="utf-8"
        )
        readme = ROOT / "README.md"
        if readme.is_file():
            shutil.copy2(readme, stage / "README.md")
        license_file = ROOT / "LICENSE"
        if license_file.is_file():
            shutil.copy2(license_file, stage / "LICENSE")

        subprocess.run(
            ["uv", "build", "--out-dir", str(DIST_DIR), str(stage)],
            check=True,
        )

    artifacts = sorted(p.name for p in DIST_DIR.iterdir())
    print(f"Built consolidated aether-framework {version}: {', '.join(artifacts)}")
    return 0


if __name__ == "__main__":
    sys.exit(build())
