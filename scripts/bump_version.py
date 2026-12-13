# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Bump or verify lockstep versions across all Aether packages."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:[.-][0-9A-Za-z.-]+)?$")
VERSION_ASSIGN_RE = re.compile(r'^(__version__\s*=\s*")([^"]+)(")', re.MULTILINE)
CARGO_VERSION_RE = re.compile(r'^(version\s*=\s*")([^"]+)(")', re.MULTILINE)
INTERNAL_DEP_RE = re.compile(
    r'("(?:aether-framework(?:-[a-z]+)?)(?:\[[^\]]+\])?>=)([^"]+)(")'
)

INIT_FILES: tuple[Path, ...] = (
    ROOT / "packages/aether/src/aether/__init__.py",
    ROOT / "packages/core/src/aether_core/__init__.py",
    ROOT / "packages/di/src/aether_di/__init__.py",
    ROOT / "packages/http/src/aether_http/__init__.py",
    ROOT / "packages/config/src/aether_config/__init__.py",
    ROOT / "packages/cli/src/aether_cli/__init__.py",
    ROOT / "packages/testing/src/aether_testing/__init__.py",
    ROOT / "packages/events/src/aether_events/__init__.py",
    ROOT / "packages/jobs/src/aether_jobs/__init__.py",
    ROOT / "packages/integrations/database/src/aether_database/__init__.py",
    ROOT / "packages/integrations/redis/src/aether_redis/__init__.py",
    ROOT / "packages/native/python/aether_native/__init__.py",
)

CARGO_TOML = ROOT / "packages/native/Cargo.toml"

PYPROJECT_FILES: tuple[Path, ...] = (
    ROOT / "packages/aether/pyproject.toml",
    ROOT / "packages/core/pyproject.toml",
    ROOT / "packages/di/pyproject.toml",
    ROOT / "packages/http/pyproject.toml",
    ROOT / "packages/config/pyproject.toml",
    ROOT / "packages/cli/pyproject.toml",
    ROOT / "packages/testing/pyproject.toml",
    ROOT / "packages/events/pyproject.toml",
    ROOT / "packages/jobs/pyproject.toml",
    ROOT / "packages/integrations/database/pyproject.toml",
    ROOT / "packages/integrations/redis/pyproject.toml",
)


def _read_versions() -> dict[Path, str]:
    """Return a mapping of version source files to their declared version."""
    versions: dict[Path, str] = {}
    for path in INIT_FILES:
        match = VERSION_ASSIGN_RE.search(path.read_text(encoding="utf-8"))
        if match is None:
            raise ValueError(f"Missing __version__ in {path.relative_to(ROOT)}")
        versions[path] = match.group(2)

    cargo_match = CARGO_VERSION_RE.search(CARGO_TOML.read_text(encoding="utf-8"))
    if cargo_match is None:
        raise ValueError(f"Missing version in {CARGO_TOML.relative_to(ROOT)}")
    versions[CARGO_TOML] = cargo_match.group(2)
    return versions


def check_versions(expected: str | None = None) -> int:
    """Verify all package versions match each other (and optional expected value)."""
    versions = _read_versions()
    unique = sorted(set(versions.values()))
    if len(unique) != 1:
        print("Version mismatch detected:", file=sys.stderr)
        for path, ver in versions.items():
            print(f"  {path.relative_to(ROOT)}: {ver}", file=sys.stderr)
        return 1

    current = unique[0]
    if expected is not None and current != expected:
        print(
            f"Version mismatch: packages are at {current}, expected {expected}",
            file=sys.stderr,
        )
        return 1

    print(f"All {len(versions)} package versions match: {current}")
    return 0


def bump_versions(new_version: str) -> int:
    """Update all package versions, Cargo.toml, and internal dependency bounds."""
    if not SEMVER_RE.match(new_version):
        print(f"Invalid version: {new_version}", file=sys.stderr)
        return 1

    updated = 0
    for path in INIT_FILES:
        text = path.read_text(encoding="utf-8")
        new_text, count = VERSION_ASSIGN_RE.subn(
            rf"\g<1>{new_version}\g<3>", text, count=1
        )
        if count != 1:
            rel = path.relative_to(ROOT)
            raise ValueError(f"Failed to update __version__ in {rel}")
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            updated += 1

    cargo_text = CARGO_TOML.read_text(encoding="utf-8")
    new_cargo, count = CARGO_VERSION_RE.subn(
        rf"\g<1>{new_version}\g<3>", cargo_text, count=1
    )
    if count != 1:
        raise ValueError(f"Failed to update version in {CARGO_TOML.relative_to(ROOT)}")
    if new_cargo != cargo_text:
        CARGO_TOML.write_text(new_cargo, encoding="utf-8")
        updated += 1

    for path in PYPROJECT_FILES:
        text = path.read_text(encoding="utf-8")
        new_text = INTERNAL_DEP_RE.sub(rf"\g<1>{new_version}\g<3>", text)
        if new_text != text:
            path.write_text(new_text, encoding="utf-8")
            updated += 1

    print(f"Updated {updated} file(s) to version {new_version}")
    return check_versions(expected=new_version)


def main() -> int:
    """Parse CLI arguments and run version check or lockstep bump."""
    parser = argparse.ArgumentParser(
        description="Verify or bump lockstep versions across all Aether packages."
    )
    parser.add_argument(
        "version",
        nargs="?",
        help="New semantic version to apply (e.g. 0.2.0). Omit with --check.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify all package versions match without modifying files.",
    )
    parser.add_argument(
        "--expect",
        help="Expected version string when used with --check.",
    )
    args = parser.parse_args()

    if args.check:
        return check_versions(expected=args.expect)
    if not args.version:
        parser.error("Provide a version (e.g. 0.2.0) or pass --check.")
    return bump_versions(args.version)


if __name__ == "__main__":
    raise SystemExit(main())
