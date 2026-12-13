# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Typed schema and lock verification for Aether backend project manifests."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from aether_config.settings import Settings


@dataclass(frozen=True, slots=True)
class ServerSettings:
    """ASGI server bind options used by development and production commands."""

    host: str = "127.0.0.1"
    port: int = 8000
    workers: int = 1


@dataclass(frozen=True, slots=True)
class ProjectConfig(Settings):
    """Project manifest settings for the ASGI import target and server."""

    _copyright: str = "Copyright (c) 2026 Aether contributors."
    _version: str = "0.1.0"
    application: str = ""
    environment: str = "development"
    server: ServerSettings = ServerSettings()


def _sha256_digest(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def verify_project_lock(config_path: Path, config: ProjectConfig) -> None:
    """Verify that adjacent ``aether.lock`` matches ``config_path`` and ``uv.lock``."""
    target_lock = config_path.with_name("aether.lock")
    try:
        lock = json.loads(target_lock.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(
            f"Project lock is missing or invalid at {target_lock}; "
            f"run 'aether lock': {error}"
        ) from error
    if not isinstance(lock, dict):
        raise ValueError("aether.lock must contain a JSON object")
    if lock.get("format_version") != 1:
        raise ValueError(f"Unsupported aether.lock format_version in {target_lock}")
    project = lock.get("project")
    resolver = lock.get("resolver")
    packages = lock.get("packages")
    if (
        not isinstance(project, dict)
        or not isinstance(resolver, dict)
        or not isinstance(packages, list)
        or not packages
    ):
        raise ValueError(
            "aether.lock is missing required project, resolver, or packages"
        )
    if project.get("config_file") != config_path.name:
        raise ValueError("aether.lock project.config_file does not match manifest name")
    if project.get("config_sha256") != _sha256_digest(config_path.read_bytes()):
        raise ValueError(
            f"{config_path.name} differs from aether.lock; run 'aether lock'"
        )
    if project.get("application") != config.application:
        raise ValueError(
            "aether.lock application differs from manifest; run 'aether lock'"
        )
    resolver_name = resolver.get("lockfile")
    if isinstance(resolver_name, str) and resolver_name:
        resolver_path = config_path.with_name(resolver_name)
        try:
            resolver_bytes = resolver_path.read_bytes()
        except OSError as error:
            raise ValueError(
                f"Resolver lockfile {resolver_path} is missing: {error}"
            ) from error
        if resolver.get("lockfile_sha256") != _sha256_digest(resolver_bytes):
            raise ValueError(
                f"{resolver_name} differs from aether.lock; run 'aether lock'"
            )


def load_and_verify_project(
    config_path: str | Path,
    *,
    env_prefix: str = "AETHER",
    require_lock: bool = True,
) -> ProjectConfig:
    """Load ``aether.config.json`` and verify ``aether.lock`` integrity at startup."""
    resolved = Path(config_path)
    config = ProjectConfig.load(file=resolved, env_prefix=env_prefix)
    if require_lock:
        verify_project_lock(resolved, config)
    return config


__all__ = [
    "ProjectConfig",
    "ServerSettings",
    "load_and_verify_project",
    "verify_project_lock",
]
