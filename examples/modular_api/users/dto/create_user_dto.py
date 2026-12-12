# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Request DTO for creating a user."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CreateUserDto:
    """Validated fields required to create a user."""

    name: str
    email: str
