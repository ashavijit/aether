# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Request DTO for replacing a user's editable fields."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class UpdateUserDto:
    """Complete editable field set accepted by the PUT endpoint."""

    name: str
    email: str
