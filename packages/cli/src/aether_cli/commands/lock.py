# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Dependency lock generation and verification commands."""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path

from aether_config import ProjectConfig

from aether_cli.commands.config_check import CLI_VERSION, validate_config

_LOCK_FILE = "aether.lock"


def lock_path(config_path: Path) -> Path:
    """Return the ``aether.lock`` path adjacent to ``config_path``."""
    return config_path.with_name(_LOCK_FILE)


def write_lock(config_path: Path) -> None:
    """Write ``aether.lock`` from the project config and resolved ``uv.lock``."""
    config = ProjectConfig.load(file=config_path, env_prefix="AETHER")
    validate_config(config)
    resolver_lock_path = config_path.with_name("uv.lock")
    try:
        resolver_bytes = resolver_lock_path.read_bytes()
        resolver_lock = tomllib.loads(resolver_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ValueError(
            f"Resolved uv.lock is missing or invalid at {resolver_lock_path}; "
            "run 'uv lock' first"
        ) from error
    packages = _locked_packages(resolver_lock)
    if not packages:
        raise ValueError("uv.lock does not contain any resolved packages")
    _validate_locked_packages(packages)
    python_requirement = resolver_lock.get("requires-python", ">=3.12")
    if not isinstance(python_requirement, str):
        raise ValueError("uv.lock is missing its Python version requirement")
    lock = {
        "_copyright": "Copyright (c) 2026 Aether contributors.",
        "_version": CLI_VERSION,
        "format_version": 1,
        "project": {
            "config_file": config_path.name,
            "config_sha256": _sha256(config_path.read_bytes()),
            "application": config.application,
            "environment": config.environment,
        },
        "python": {"requires": python_requirement},
        "resolver": {
            "name": "uv",
            "lockfile": resolver_lock_path.name,
            "lockfile_sha256": _sha256(resolver_bytes),
        },
        "packages": packages,
    }
    lock_path(config_path).write_text(
        json.dumps(lock, indent=2) + "\n", encoding="utf-8"
    )


def check_lock(config_path: Path, config: ProjectConfig) -> None:
    """Verify that ``aether.lock`` matches ``aether.config.json`` and ``uv.lock``."""
    target_lock = lock_path(config_path)
    try:
        lock = json.loads(target_lock.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(
            f"Production lock is missing or invalid; run 'aether lock': {error}"
        ) from error
    if not isinstance(lock, dict):
        raise ValueError("aether.lock must contain a JSON object")
    project = lock.get("project")
    resolver = lock.get("resolver")
    python = lock.get("python")
    if (
        lock.get("_copyright") != "Copyright (c) 2026 Aether contributors."
        or lock.get("format_version") != 1
        or not isinstance(project, dict)
    ):
        raise ValueError("aether.lock has an unsupported schema; run 'aether lock'")
    if project.get("config_file") != config_path.name:
        raise ValueError("aether.lock names a different project config")
    if (
        project.get("application") != config.application
        or project.get("environment") != config.environment
    ):
        raise ValueError("Project target or environment differs from aether.lock")
    if not isinstance(python, dict) or not isinstance(python.get("requires"), str):
        raise ValueError("aether.lock is missing Python version requirements")
    if not isinstance(resolver, dict) or resolver.get("name") != "uv":
        raise ValueError("aether.lock does not identify the uv resolver")
    expected_config = _sha256(config_path.read_bytes())
    if project.get("config_sha256") != expected_config:
        raise ValueError("Project config differs from aether.lock; run 'aether lock'")
    if lock.get("_version") != CLI_VERSION:
        raise ValueError("aether.lock uses an unsupported Aether CLI version")
    if resolver.get("lockfile") != "uv.lock":
        raise ValueError("aether.lock must resolve against the sibling uv.lock")
    resolver_lock_path = config_path.with_name("uv.lock")
    try:
        resolver_bytes = resolver_lock_path.read_bytes()
        resolver_data = tomllib.loads(resolver_bytes.decode("utf-8"))
    except OSError as error:
        raise ValueError(f"Resolver lock is missing: {resolver_lock_path}") from error
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise ValueError(f"Resolver lock is invalid: {resolver_lock_path}") from error
    expected_resolver = _sha256(resolver_bytes)
    if resolver.get("lockfile_sha256") != expected_resolver:
        raise ValueError("uv.lock differs from aether.lock; run 'aether lock'")
    locked_packages = lock.get("packages")
    _validate_locked_packages(locked_packages)
    if locked_packages != _locked_packages(resolver_data):
        raise ValueError("Package pins differ from uv.lock; run 'aether lock'")


def _locked_packages(lock_data: dict[str, object]) -> list[dict[str, object]]:
    raw_packages = lock_data.get("package", [])
    if not isinstance(raw_packages, list):
        raise ValueError("uv.lock package entries must be a list")
    packages: list[dict[str, object]] = []
    for package in raw_packages:
        if not isinstance(package, dict):
            raise ValueError("uv.lock contains an invalid package record")
        name = package.get("name")
        version = package.get("version")
        if not isinstance(name, str) or not isinstance(version, str):
            continue
        source = package.get("source", {})
        if not isinstance(source, dict):
            source = {}
        is_workspace = "editable" in source or "directory" in source
        hashes: set[str] = set()
        sdist = package.get("sdist")
        if isinstance(sdist, dict):
            sdist_hash = sdist.get("hash")
            if isinstance(sdist_hash, str):
                hashes.add(sdist_hash)
        wheels = package.get("wheels", [])
        if isinstance(wheels, list):
            for wheel in wheels:
                if isinstance(wheel, dict):
                    wheel_hash = wheel.get("hash")
                    if isinstance(wheel_hash, str):
                        hashes.add(wheel_hash)
        packages.append(
            {
                "name": name,
                "version": version,
                "source": {
                    "type": "workspace" if is_workspace else "registry",
                    "url": str(
                        source.get(
                            "registry",
                            source.get("editable", source.get("directory", "workspace"))
                            if is_workspace
                            else "https://pypi.org/simple",
                        )
                    ),
                },
                "hashes": sorted(hashes),
            }
        )
    return sorted(packages, key=lambda item: str(item["name"]).lower())


def _validate_locked_packages(value: object) -> None:
    if not isinstance(value, list) or not value:
        raise ValueError("aether.lock has no resolved package records")
    for package in value:
        if not isinstance(package, dict):
            raise ValueError("aether.lock contains an invalid package record")
        name = package.get("name")
        version = package.get("version")
        if not isinstance(name, str) or not isinstance(version, str):
            raise ValueError("Every locked package requires an exact name and version")
        if not re.fullmatch(r"[0-9][A-Za-z0-9.!+_-]*", version):
            raise ValueError(f"Locked package version is not exact: {version!r}")
        source = package.get("source")
        hashes = package.get("hashes")
        if not isinstance(source, dict) or source.get("type") not in {
            "workspace",
            "registry",
        }:
            raise ValueError("Every locked package requires a valid source")
        if not isinstance(source.get("url"), str):
            raise ValueError(f"Locked package {name} is missing its source URL")
        if source["type"] == "registry" and (
            not isinstance(hashes, list) or not hashes
        ):
            raise ValueError(f"Registry package {name} is missing artifact hashes")
        if isinstance(hashes, list) and any(
            not isinstance(digest, str)
            or re.fullmatch(r"sha256:[a-f0-9]{64}", digest) is None
            for digest in hashes
        ):
            raise ValueError(f"Locked package {name} has an invalid hash")


def _sha256(contents: bytes) -> str:
    return f"sha256:{hashlib.sha256(contents).hexdigest()}"


__all__ = ["check_lock", "lock_path", "write_lock"]
