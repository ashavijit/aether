# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Partial update DTO for the user feature."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PatchUserDto:
    """Input payload for partially updating an existing user."""

    name: str | None = None
    email: str | None = None
