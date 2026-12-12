# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Token(Generic[T]):
    """A named, hashable token for interfaces or values without a class token."""

    name: str

    def __repr__(self) -> str:
        return f"Token({self.name!r})"


@dataclass(frozen=True, slots=True)
class Inject:
    """Select an explicit provider token in an ``Annotated`` parameter."""

    token: object
