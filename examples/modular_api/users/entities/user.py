# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""User domain entity returned by the example API."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class User:
    """Public user record persisted by the example repository."""

    id: int
    name: str
    email: str
