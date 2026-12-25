# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Database adapter contracts and SQLite integration for Aether."""

from __future__ import annotations

__version__ = "0.1.2"

from aether_database.adapter import (
    DatabaseAdapter,
    DatabaseConfig,
    DatabaseModule,
    PostgresDatabase,
    SqliteDatabase,
)

__all__ = [
    "__version__",
    "DatabaseAdapter",
    "DatabaseConfig",
    "DatabaseModule",
    "PostgresDatabase",
    "SqliteDatabase",
]
