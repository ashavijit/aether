# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Database adapter protocol, SQLite implementation, and ``DatabaseModule``."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from aether_core import DynamicModule, Module
from aether_di import Provider


@dataclass(frozen=True, slots=True)
class DatabaseConfig:
    """Connection configuration for a database adapter."""

    dsn: str = ":memory:"


class DatabaseAdapter(Protocol):
    """Structural async interface for relational database integrations."""

    async def execute(self, sql: str, params: Sequence[object] = ()) -> int:
        """Execute a statement and return affected row count."""
        ...

    async def fetch_all(
        self, sql: str, params: Sequence[object] = ()
    ) -> list[dict[str, object]]:
        """Execute a query and return all rows as dictionaries."""
        ...

    async def fetch_one(
        self, sql: str, params: Sequence[object] = ()
    ) -> dict[str, object] | None:
        """Execute a query and return the first row or ``None``."""
        ...

    async def close(self) -> None:
        """Close underlying database connections."""
        ...


class SqliteDatabase:
    """Async SQLite adapter backed by ``sqlite3`` and ``asyncio.to_thread``."""

    def __init__(self, config: DatabaseConfig) -> None:
        """Configure the SQLite connection target."""
        self._config = config
        self._conn: sqlite3.Connection | None = None

    async def on_module_init(self) -> None:
        """Open the SQLite connection during module initialization."""
        self._conn = await asyncio.to_thread(
            sqlite3.connect,
            self._config.dsn,
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row

    async def execute(self, sql: str, params: Sequence[object] = ()) -> int:
        """Execute a SQL statement and commit."""
        conn = self._require_connection()

        def _run() -> int:
            cursor = conn.execute(sql, tuple(params))
            conn.commit()
            return cursor.rowcount

        return await asyncio.to_thread(_run)

    async def fetch_all(
        self, sql: str, params: Sequence[object] = ()
    ) -> list[dict[str, object]]:
        """Run a SELECT query and return rows as dictionaries."""
        conn = self._require_connection()

        def _run() -> list[dict[str, object]]:
            cursor = conn.execute(sql, tuple(params))
            return [dict(row) for row in cursor.fetchall()]

        return await asyncio.to_thread(_run)

    async def fetch_one(
        self, sql: str, params: Sequence[object] = ()
    ) -> dict[str, object] | None:
        """Run a SELECT query and return the first row or ``None``."""
        rows = await self.fetch_all(sql, params)
        return rows[0] if rows else None

    async def close(self) -> None:
        """Close the SQLite connection if open."""
        if self._conn is not None:
            conn = self._conn
            self._conn = None
            await asyncio.to_thread(conn.close)

    def _require_connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("SqliteDatabase is not initialized")
        return self._conn


@Module()
class DatabaseModule:
    """Dynamic module registering a ``DatabaseAdapter`` provider."""

    @classmethod
    def for_root(
        cls,
        dsn: str = ":memory:",
        *,
        global_module: bool = False,
    ) -> DynamicModule:
        """Configure ``DatabaseModule`` with a SQLite DSN."""
        config = DatabaseConfig(dsn=dsn)
        return DynamicModule(
            module=cls,
            providers=(
                Provider(provide=DatabaseConfig, use_value=config),
                SqliteDatabase,
                Provider(provide=DatabaseAdapter, use_existing=SqliteDatabase),
            ),
            exports=(DatabaseConfig, SqliteDatabase, DatabaseAdapter),
            global_module=global_module,
        )

    @classmethod
    def for_root_async(
        cls,
        *,
        use_factory: Callable[..., object],
        inject: Sequence[object] = (),
        global_module: bool = False,
    ) -> DynamicModule:
        """Configure ``DatabaseModule`` asynchronously via a DI factory."""
        return DynamicModule(
            module=cls,
            providers=(
                Provider(
                    provide=DatabaseConfig,
                    use_factory=use_factory,
                    inject=tuple(inject),
                ),
                SqliteDatabase,
                Provider(provide=DatabaseAdapter, use_existing=SqliteDatabase),
            ),
            exports=(DatabaseConfig, SqliteDatabase, DatabaseAdapter),
            global_module=global_module,
        )


__all__ = [
    "DatabaseAdapter",
    "DatabaseConfig",
    "DatabaseModule",
    "SqliteDatabase",
]
