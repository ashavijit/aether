# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Typed settings loading for Aether applications."""

from __future__ import annotations

import json
import os
import types
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import TypeVar, Union, cast, get_args, get_origin, get_type_hints

SettingsT = TypeVar("SettingsT", bound="Settings")


class Settings:
    """Base class for dataclass settings loaded from JSON and environment values."""

    @classmethod
    def load(
        cls: type[SettingsT],
        *,
        file: str | Path,
        env_prefix: str,
        environ: Mapping[str, str] | None = None,
    ) -> SettingsT:
        """Load and validate this settings dataclass from JSON and environment."""
        return load_settings(
            cls,
            file=file,
            env_prefix=env_prefix,
            environ=environ,
        )


def load_settings(
    settings_type: type[SettingsT],
    *,
    file: str | Path,
    env_prefix: str,
    environ: Mapping[str, str] | None = None,
) -> SettingsT:
    """Load a settings dataclass, applying prefixed environment overrides."""
    if not is_dataclass(settings_type):
        raise TypeError("Settings classes must be dataclasses")
    path = Path(file)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Cannot load settings from {path}: {error}") from error
    if not isinstance(raw, dict):
        raise ValueError(f"Settings file {path} must contain a JSON object")

    values: dict[str, object] = raw
    prefix = env_prefix.rstrip("_").upper()
    for name, value in (os.environ if environ is None else environ).items():
        if not name.startswith(f"{prefix}__"):
            continue
        parts = [part.lower() for part in name[len(prefix) + 2 :].split("__")]
        if not all(part.isidentifier() for part in parts):
            raise ValueError(f"Invalid settings environment variable {name!r}")
        _set_nested(values, parts, value)
    return cast(SettingsT, _build_dataclass(settings_type, values, settings_type.__name__))


def _build_dataclass(
    settings_type: type[object], values: Mapping[str, object], path: str
) -> object:
    if not is_dataclass(settings_type):
        raise TypeError(f"{settings_type.__qualname__} must be a dataclass")
    allowed = {item.name for item in fields(settings_type)}
    unknown = set(values) - allowed
    if unknown:
        raise ValueError(f"Unknown setting(s) at {path}: {', '.join(sorted(unknown))}")
    hints = get_type_hints(settings_type)
    converted: dict[str, object] = {}
    for item in fields(settings_type):
        if item.name not in values:
            continue
        converted[item.name] = _convert(
            values[item.name], hints.get(item.name, object), f"{path}.{item.name}"
        )
    try:
        return settings_type(**converted)
    except TypeError as error:
        raise ValueError(f"Invalid settings at {path}: {error}") from error


def _convert(value: object, annotation: object, path: str) -> object:
    origin = get_origin(annotation)
    arguments = get_args(annotation)
    if origin in (types.UnionType, Union):
        options = [item for item in arguments if item is not type(None)]
        if value is None and len(options) != len(arguments):
            return None
        errors: list[str] = []
        for option in options:
            try:
                return _convert(value, option, path)
            except ValueError as error:
                errors.append(str(error))
        raise ValueError(f"Invalid value for {path}: {'; '.join(errors)}")

    if isinstance(annotation, type) and is_dataclass(annotation):
        if not isinstance(value, Mapping):
            raise ValueError(f"{path} must be a JSON object")
        return _build_dataclass(annotation, value, path)
    if annotation is object:
        return value
    if annotation is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in {"true", "1", "yes"}:
            return True
        if isinstance(value, str) and value.lower() in {"false", "0", "no"}:
            return False
    elif annotation is int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                pass
    elif annotation is float:
        if isinstance(value, int | float) and not isinstance(value, bool):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                pass
    elif annotation is str and isinstance(value, str):
        return value
    elif isinstance(annotation, type) and isinstance(value, annotation):
        return value
    raise ValueError(f"Invalid value for {path}: expected {annotation!r}")


def _set_nested(target: dict[str, object], path: list[str], value: str) -> None:
    current = target
    for part in path[:-1]:
        child = current.setdefault(part, {})
        if not isinstance(child, dict):
            raise ValueError(f"Cannot override nested setting {'.'.join(path)}")
        current = child
    current[path[-1]] = value


__all__ = ["Settings", "SettingsT", "load_settings"]
