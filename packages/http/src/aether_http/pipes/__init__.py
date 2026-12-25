# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Validation and transformation pipes for HTTP route parameters."""

from __future__ import annotations

import dataclasses
import functools
import re
import types
from collections.abc import Mapping
from dataclasses import dataclass, is_dataclass
from enum import Enum
from typing import (
    Annotated,
    Literal,
    Protocol,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

from aether_http.exceptions import RequestValidationError


@dataclass(frozen=True, slots=True)
class Field:
    """Declarative validation and OpenAPI schema constraints for ``Annotated``."""

    gt: float | None = None
    ge: float | None = None
    lt: float | None = None
    le: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None
    description: str | None = None
    example: object | None = None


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
                    pydantic_errors: list[dict[str, object]] = []
                    errors_fn = getattr(error, "errors", None)
                    if callable(errors_fn):
                        raw_errors = errors_fn()
                        if isinstance(raw_errors, list):
                            for item in raw_errors:
                                if isinstance(item, Mapping):
                                    pydantic_errors.append(
                                        {
                                            "loc": list(item.get("loc", ())),
                                            "msg": str(
                                                item.get("msg", "Invalid value")
                                            ),
                                            "type": str(
                                                item.get("type", "value_error")
                                            ),
                                        }
                                    )
                    raise RequestValidationError(
                        f"Validation failed for {metadata.data or metadata.type}: "
                        f"{error}",
                        errors=pydantic_errors,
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


def _apply_field_constraints(
    value: object, constraints: tuple[Field, ...], loc: list[str]
) -> object:
    errors: list[dict[str, object]] = []
    for field in constraints:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if field.gt is not None and not (value > field.gt):
                errors.append(
                    {
                        "loc": loc,
                        "msg": f"Input should be greater than {field.gt}",
                        "type": "greater_than",
                    }
                )
            if field.ge is not None and not (value >= field.ge):
                errors.append(
                    {
                        "loc": loc,
                        "msg": f"Input should be greater than or equal to {field.ge}",
                        "type": "greater_than_equal",
                    }
                )
            if field.lt is not None and not (value < field.lt):
                errors.append(
                    {
                        "loc": loc,
                        "msg": f"Input should be less than {field.lt}",
                        "type": "less_than",
                    }
                )
            if field.le is not None and not (value <= field.le):
                errors.append(
                    {
                        "loc": loc,
                        "msg": f"Input should be less than or equal to {field.le}",
                        "type": "less_than_equal",
                    }
                )
        if isinstance(value, (str, list, tuple, dict, set, frozenset)):
            if field.min_length is not None and len(value) < field.min_length:
                errors.append(
                    {
                        "loc": loc,
                        "msg": (
                            f"Input should have at least {field.min_length} "
                            "items/characters"
                        ),
                        "type": "too_short",
                    }
                )
            if field.max_length is not None and len(value) > field.max_length:
                errors.append(
                    {
                        "loc": loc,
                        "msg": (
                            f"Input should have at most {field.max_length} "
                            "items/characters"
                        ),
                        "type": "too_long",
                    }
                )
        if isinstance(value, str) and field.pattern is not None:
            if re.search(field.pattern, value) is None:
                errors.append(
                    {
                        "loc": loc,
                        "msg": f"String should match pattern {field.pattern!r}",
                        "type": "string_pattern_mismatch",
                    }
                )
    if errors:
        raise RequestValidationError(
            f"Validation failed for {'.'.join(loc)}: {errors[0]['msg']}",
            errors=errors,
        )
    return value


def _coerce_value(value: object, annotation: object, name: str) -> object:
    origin = get_origin(annotation)
    arguments = get_args(annotation)

    constraints: tuple[Field, ...] = ()
    while origin is Annotated and arguments:
        constraints = (
            *constraints,
            *(item for item in arguments[1:] if isinstance(item, Field)),
        )
        annotation = arguments[0]
        origin = get_origin(annotation)
        arguments = get_args(annotation)

    loc = name.split(".")

    if origin is Literal:
        if value not in arguments:
            raise RequestValidationError(
                f"Invalid value for {name!r}: expected one of {arguments!r}",
                errors=[
                    {
                        "loc": loc,
                        "msg": f"Input should be one of {list(arguments)!r}",
                        "type": "literal_error",
                    }
                ],
            )
        return _apply_field_constraints(value, constraints, loc)

    if origin in (Union, types.UnionType):
        choices = [item for item in arguments if item is not type(None)]
        if value is None:
            if len(choices) != len(arguments):
                return None
            raise RequestValidationError(
                f"Value for {name!r} cannot be null",
                errors=[
                    {
                        "loc": loc,
                        "msg": "Input should not be null",
                        "type": "null_error",
                    }
                ],
            )
        if len(choices) == 1:
            coerced = _coerce_value(value, choices[0], name)
            return _apply_field_constraints(coerced, constraints, loc)
        for choice in choices:
            try:
                coerced = _coerce_value(value, choice, name)
            except RequestValidationError:
                continue
            return _apply_field_constraints(coerced, constraints, loc)
        raise RequestValidationError(
            f"Invalid value for {name!r}: did not match any union variant",
            errors=[
                {
                    "loc": loc,
                    "msg": "Input did not match any allowed type",
                    "type": "union_tag_invalid",
                }
            ],
        )
    elif value is None:
        raise RequestValidationError(
            f"Value for {name!r} cannot be null",
            errors=[
                {"loc": loc, "msg": "Input should not be null", "type": "null_error"}
            ],
        )

    try:
        if annotation is object:
            return _apply_field_constraints(value, constraints, loc)
        if annotation is bool:
            coerced_bool = (
                value
                if isinstance(value, bool)
                else _PARSE_BOOL_PIPE.transform(
                    value, ArgumentMetadata(type="custom", metatype=bool, data=name)
                )
            )
            return _apply_field_constraints(coerced_bool, constraints, loc)
        if isinstance(annotation, type) and issubclass(annotation, Enum):
            return _apply_field_constraints(annotation(value), constraints, loc)
        if isinstance(annotation, type) and is_dataclass(annotation):
            if not isinstance(value, Mapping):
                raise ValueError("expected a JSON object")
            field_names, field_hints, required_fields = _dataclass_plan(annotation)
            unknown_fields = [k for k in value if k not in field_names]
            if unknown_fields:
                raise ValueError(
                    f"unexpected field(s): {', '.join(sorted(unknown_fields))}"
                )
            missing_fields = [k for k in required_fields if k not in value]
            if missing_fields:
                missing_errors: list[dict[str, object]] = [
                    {
                        "loc": [*loc, field_name],
                        "msg": "Field required",
                        "type": "missing",
                    }
                    for field_name in sorted(missing_fields)
                ]
                missing_list = ", ".join(sorted(missing_fields))
                raise RequestValidationError(
                    f"Missing required field(s) in {name!r}: {missing_list}",
                    errors=missing_errors,
                )
            converted = {
                field_name: _coerce_value(
                    field_value,
                    field_hints.get(field_name, object),
                    f"{name}.{field_name}",
                )
                for field_name, field_value in value.items()
            }
            return _apply_field_constraints(annotation(**converted), constraints, loc)
        if annotation is str:
            return _apply_field_constraints(str(value), constraints, loc)
        if annotation is int:
            coerced_int = (
                value
                if isinstance(value, int) and not isinstance(value, bool)
                else _PARSE_INT_PIPE.transform(
                    value, ArgumentMetadata(type="custom", metatype=int, data=name)
                )
            )
            return _apply_field_constraints(coerced_int, constraints, loc)
        if annotation is float:
            if isinstance(value, bool):
                raise ValueError("expected float")
            coerced_float = (
                float(value) if isinstance(value, (int, float)) else float(str(value))
            )
            return _apply_field_constraints(coerced_float, constraints, loc)
        if origin is list and isinstance(value, list):
            item_type: object = arguments[0] if arguments else object
            coerced_list = [
                _coerce_value(item, item_type, f"{name}.{idx}")
                for idx, item in enumerate(value)
            ]
            return _apply_field_constraints(coerced_list, constraints, loc)
        if origin is dict and isinstance(value, Mapping):
            key_type: object = arguments[0] if arguments else object
            val_type: object = arguments[1] if len(arguments) > 1 else object
            coerced_dict = {
                _coerce_value(k, key_type, f"{name}.{k}"): _coerce_value(
                    v, val_type, f"{name}.{k}"
                )
                for k, v in value.items()
            }
            return _apply_field_constraints(coerced_dict, constraints, loc)
        return _apply_field_constraints(value, constraints, loc)
    except RequestValidationError:
        raise
    except (NameError, TypeError, ValueError) as error:
        raise RequestValidationError(
            f"Invalid value for {name!r}: {error}",
            errors=[{"loc": loc, "msg": str(error), "type": "value_error"}],
        ) from error


@functools.lru_cache(maxsize=512)
def _dataclass_plan(
    cls: type[object],
) -> tuple[frozenset[str], dict[str, object], frozenset[str]]:
    if not is_dataclass(cls):
        raise TypeError(f"{cls.__qualname__} must be a dataclass")
    hints = get_type_hints(cls, include_extras=True)
    fields = dataclasses.fields(cls)
    field_names = frozenset(item.name for item in fields)
    required = frozenset(
        item.name
        for item in fields
        if item.default is dataclasses.MISSING
        and item.default_factory is dataclasses.MISSING
    )
    return field_names, hints, required


def filter_response_model(value: object, model: object) -> object:
    """Filter and coerce ``value`` according to a ``response_model`` type."""
    if model is None or model is object:
        return value
    origin = get_origin(model)
    args = get_args(model)
    if origin is Annotated and args:
        return filter_response_model(value, args[0])
    if origin in (Union, types.UnionType):
        if value is None and type(None) in args:
            return None
        non_null = [choice for choice in args if choice is not type(None)]
        # 1. Exact runtime instance match (e.g., Dog instance for Union[Cat, Dog])
        for choice in non_null:
            if isinstance(choice, type) and isinstance(value, choice):
                return filter_response_model(value, choice)
        # 2. Best dataclass field-set match for Mapping payloads
        if isinstance(value, Mapping):
            best_choice: object | None = None
            best_score = -1
            for choice in non_null:
                if isinstance(choice, type) and is_dataclass(choice):
                    field_names, _, required = _dataclass_plan(choice)
                    if all(req in value for req in required):
                        overlap = sum(1 for k in value if k in field_names)
                        if overlap > best_score:
                            best_score = overlap
                            best_choice = choice
            if best_choice is not None:
                return filter_response_model(value, best_choice)
        for choice in non_null:
            try:
                return filter_response_model(value, choice)
            except Exception:
                continue
    if origin in (list, tuple, set, frozenset) and isinstance(
        value, (list, tuple, set, frozenset)
    ):
        item_model: object = args[0] if args else object
        items = [filter_response_model(item, item_model) for item in value]
        if origin is tuple:
            return tuple(items)
        return items
    if isinstance(model, type):
        model_validate = getattr(model, "model_validate", None)
        if callable(model_validate):
            validated = model_validate(value)
            model_dump = getattr(validated, "model_dump", None)
            if callable(model_dump):
                return model_dump()
            return validated
        if is_dataclass(model):
            raw: Mapping[str, object]
            if is_dataclass(value) and not isinstance(value, type):
                raw = {
                    f.name: getattr(value, f.name) for f in dataclasses.fields(value)
                }
            elif isinstance(value, Mapping):
                raw = value
            else:
                return value
            _, hints, _ = _dataclass_plan(model)
            filtered: dict[str, object] = {}
            for dc_field in dataclasses.fields(model):
                if dc_field.name in raw:
                    filtered[dc_field.name] = filter_response_model(
                        raw[dc_field.name], hints.get(dc_field.name, object)
                    )
                elif dc_field.default is not dataclasses.MISSING:
                    filtered[dc_field.name] = dc_field.default
                elif dc_field.default_factory is not dataclasses.MISSING:
                    filtered[dc_field.name] = dc_field.default_factory()
                else:
                    raise ValueError(
                        f"Missing required response_model field "
                        f"{dc_field.name!r} for {model.__qualname__}"
                    )
            return filtered
    return value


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
    "Field",
    "LowercasePipe",
    "ParseBoolPipe",
    "ParseIntPipe",
    "PipeTransform",
    "TrimPipe",
    "ValidationPipe",
    "filter_response_model",
]
