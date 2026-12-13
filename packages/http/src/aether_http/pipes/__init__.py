# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Validation and transformation pipes for HTTP route parameters."""

from __future__ import annotations

import dataclasses
import functools
import types
from collections.abc import Mapping
from dataclasses import dataclass, is_dataclass
from enum import Enum
from typing import Literal, Protocol, Union, get_args, get_origin, get_type_hints

from aether_http.exceptions import RequestValidationError


@dataclass(frozen=True, slots=True)
class ArgumentMetadata:
    """Metadata describing one controller parameter passed through a pipe."""

    type: Literal["body", "query", "param", "header", "custom"]
    metatype: object
    data: str | None = None


class PipeTransform(Protocol):
    """Structural interface for parameter validation and transformation pipes."""

    def transform(self, value: object, metadata: ArgumentMetadata) -> object:
        """Transform or validate ``value`` for ``metadata``."""


class ValidationPipe:
    """Validate and coerce inputs into dataclasses, Pydantic models, or scalars.

    Supports optional Pydantic ``BaseModel`` classes via ``model_validate``
    without requiring Pydantic as a hard dependency.
    """

    def transform(self, value: object, metadata: ArgumentMetadata) -> object:
        """Validate ``value`` against ``metadata.metatype``."""
        target = metadata.metatype
        if target is object or target is None:
            return value
        if isinstance(target, type):
            if isinstance(value, target):
                return value
            model_validate = getattr(target, "model_validate", None)
            if callable(model_validate):
                try:
                    return model_validate(value)
                except Exception as error:
                    raise RequestValidationError(
                        f"Validation failed for {metadata.data or metadata.type}: "
                        f"{error}"
                    ) from error
        return _coerce_value(value, target, metadata.data or metadata.type)


class ParseIntPipe:
    """Parse an incoming string or numeric parameter into an ``int``."""

    def transform(self, value: object, metadata: ArgumentMetadata) -> int:
        """Convert ``value`` to ``int`` or raise ``RequestValidationError``."""
        if isinstance(value, bool):
            raise RequestValidationError(
                f"Validation failed for {metadata.data or metadata.type}: expected int"
            )
        if isinstance(value, int):
            return value
        try:
            return int(str(value))
        except (TypeError, ValueError) as error:
            raise RequestValidationError(
                f"Validation failed for {metadata.data or metadata.type}: expected int"
            ) from error


class ParseBoolPipe:
    """Parse boolean query, path, or header values."""

    def transform(self, value: object, metadata: ArgumentMetadata) -> bool:
        """Convert ``value`` to ``bool`` or raise ``RequestValidationError``."""
        if isinstance(value, bool):
            return value
        lowered = str(value).strip().lower()
        if lowered in {"true", "1", "yes", "on"}:
            return True
        if lowered in {"false", "0", "no", "off"}:
            return False
        raise RequestValidationError(
            f"Validation failed for {metadata.data or metadata.type}: expected bool"
        )


class DefaultValuePipe:
    """Substitute a default value when an incoming argument is ``None``."""

    def __init__(self, default: object) -> None:
        """Store the fallback value returned when input is ``None``."""
        self._default = default

    def transform(self, value: object, metadata: ArgumentMetadata) -> object:
        """Return ``self._default`` if ``value is None``, otherwise ``value``."""
        return self._default if value is None else value


def _coerce_value(value: object, annotation: object, name: str) -> object:
    origin = get_origin(annotation)
    arguments = get_args(annotation)

    if origin in (Union, types.UnionType):
        choices = [item for item in arguments if item is not type(None)]
        if value is None:
            if len(choices) != len(arguments):
                return None
            raise RequestValidationError(f"Value for {name!r} cannot be null")
        if len(choices) == 1:
            annotation = choices[0]
            origin = get_origin(annotation)
            arguments = get_args(annotation)
    elif value is None:
        raise RequestValidationError(f"Value for {name!r} cannot be null")

    try:
        if annotation is object:
            return value
        if annotation is bool:
            if isinstance(value, bool):
                return value
            return _PARSE_BOOL_PIPE.transform(
                value, ArgumentMetadata(type="custom", metatype=bool, data=name)
            )
        if isinstance(annotation, type) and issubclass(annotation, Enum):
            return annotation(value)
        if isinstance(annotation, type) and is_dataclass(annotation):
            if not isinstance(value, Mapping):
                raise ValueError("expected a JSON object")
            field_names, field_hints = _dataclass_plan(annotation)
            unknown_fields = [k for k in value if k not in field_names]
            if unknown_fields:
                raise ValueError(
                    f"unexpected field(s): {', '.join(sorted(unknown_fields))}"
                )
            converted = {
                field_name: _coerce_value(
                    field_value,
                    field_hints.get(field_name, object),
                    f"{name}.{field_name}",
                )
                for field_name, field_value in value.items()
            }
            return annotation(**converted)
        if annotation is str:
            return str(value)
        if annotation is int:
            if isinstance(value, int) and not isinstance(value, bool):
                return value
            return _PARSE_INT_PIPE.transform(
                value, ArgumentMetadata(type="custom", metatype=int, data=name)
            )
        if annotation is float:
            if isinstance(value, bool):
                raise ValueError("expected float")
            if isinstance(value, (int, float)):
                return float(value)
            return float(str(value))
        if origin is list and isinstance(value, list):
            item_type: object = arguments[0] if arguments else object
            return [_coerce_value(item, item_type, name) for item in value]
        if origin is dict and isinstance(value, Mapping):
            return dict(value)
        return value
    except RequestValidationError:
        raise
    except (NameError, TypeError, ValueError) as error:
        raise RequestValidationError(f"Invalid value for {name!r}: {error}") from error


@functools.lru_cache(maxsize=512)
def _dataclass_plan(cls: type[object]) -> tuple[frozenset[str], dict[str, object]]:
    if not is_dataclass(cls):
        raise TypeError(f"{cls.__qualname__} must be a dataclass")
    hints = get_type_hints(cls, include_extras=True)
    field_names = frozenset(item.name for item in dataclasses.fields(cls))
    return field_names, hints


_PARSE_BOOL_PIPE = ParseBoolPipe()
_PARSE_INT_PIPE = ParseIntPipe()


class TrimPipe:
    """Pipe that strips leading and trailing whitespace from string arguments."""

    def transform(self, value: object, metadata: ArgumentMetadata) -> object:
        """Return ``value.strip()`` for strings, leaving non-strings unchanged."""
        del metadata
        if isinstance(value, str):
            return value.strip()
        return value


class LowercasePipe:
    """Pipe that normalizes string arguments to lowercase."""

    def transform(self, value: object, metadata: ArgumentMetadata) -> object:
        """Return ``value.lower()`` for strings, leaving non-strings unchanged."""
        del metadata
        if isinstance(value, str):
            return value.lower()
        return value


__all__ = [
    "ArgumentMetadata",
    "DefaultValuePipe",
    "LowercasePipe",
    "ParseBoolPipe",
    "ParseIntPipe",
    "PipeTransform",
    "TrimPipe",
    "ValidationPipe",
]
