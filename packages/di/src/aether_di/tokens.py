# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Token[T]:
    """A named, hashable token for interfaces or values without a class token."""

    name: str

    def __repr__(self) -> str:
        return f"Token({self.name!r})"


@dataclass(frozen=True, slots=True)
class Inject:
    """Select an explicit provider token in an ``Annotated`` parameter."""

    token: object


@dataclass(frozen=True, slots=True)
class Optional:
    """Mark an ``Annotated`` constructor dependency as optional."""


@dataclass(frozen=True, slots=True)
class ForwardRef:
    """Deferred reference to a module or provider token."""

    resolver: Callable[[], object]

    def resolve(self) -> object:
        """Evaluate and return the referenced target."""
        return self.resolver()


def forward_ref(resolver: Callable[[], object]) -> ForwardRef:
    """Defer evaluation of a module or provider reference until resolution."""
    return ForwardRef(resolver)
