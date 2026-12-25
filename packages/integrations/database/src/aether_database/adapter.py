# Copyright (c) 2026 Aether contributors.
# Version: 0.1.0
"""Database adapter protocol, SQLite implementation, and ``DatabaseModule``."""

from __future__ import annotations

import asyncio
import importlib
import sqlite3
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal, Protocol

from aether_core import DynamicModule, Module
from aether_di import Provider


@dataclass(frozen=True, slots=True)
class DatabaseConfig:
    """Connection configuration for a database adapter."""

    dsn: str = ":memory:"
    min_pool_size: int = 1
    max_pool_size: int = 10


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
        self._in_transaction = False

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
            if not self._in_transaction:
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

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[SqliteDatabase]:
        """Run statements inside a SQLite transaction, committing or rolling back."""
        conn = self._require_connection()
        await asyncio.to_thread(conn.execute, "BEGIN")
        self._in_transaction = True
        try:
            yield self
        except BaseException:
            self._in_transaction = False
            await asyncio.to_thread(conn.rollback)
            raise
        else:
            self._in_transaction = False
            await asyncio.to_thread(conn.commit)


class _AsyncPgConnection(Protocol):
    async def execute(self, query: str, *args: object) -> str: ...
    async def fetch(self, query: str, *args: object) -> list[dict[str, object]]: ...
    async def fetchrow(self, query: str, *args: object) -> dict[str, object] | None: ...
    def transaction(self) -> _AsyncContextManager: ...


class _AsyncContextManager(Protocol):
    async def __aenter__(self) -> object: ...
    async def __aexit__(self, *args: object) -> object: ...


class _AsyncPgAcquire(Protocol):
    async def __aenter__(self) -> _AsyncPgConnection: ...
    async def __aexit__(self, *args: object) -> object: ...


class _AsyncPgPool(Protocol):
    def acquire(self) -> _AsyncPgAcquire: ...
    async def close(self) -> None: ...


class _PostgresTransactionAdapter:
    """Transaction-scoped ``DatabaseAdapter`` bound to one ``asyncpg`` connection."""

    def __init__(self, conn: _AsyncPgConnection) -> None:
        self._conn = conn

    async def execute(self, sql: str, params: Sequence[object] = ()) -> int:
        """Execute a SQL statement inside the active transaction."""
        status = await self._conn.execute(sql, *params)
        return _parse_pg_rowcount(status)

    async def fetch_all(
        self, sql: str, params: Sequence[object] = ()
    ) -> list[dict[str, object]]:
        """Run a SELECT query inside the active transaction."""
        rows = await self._conn.fetch(sql, *params)
        return [dict(row) for row in rows]

    async def fetch_one(
        self, sql: str, params: Sequence[object] = ()
    ) -> dict[str, object] | None:
        """Run a SELECT query and return the first row or ``None``."""
        row = await self._conn.fetchrow(sql, *params)
        return dict(row) if row is not None else None

    async def close(self) -> None:
        """No-op; the pool manages connection release on transaction exit."""
        return None


class PostgresDatabase:
    """Async PostgreSQL adapter backed by ``asyncpg`` connection pooling."""

    def __init__(self, config: DatabaseConfig) -> None:
        """Configure the PostgreSQL connection target and pool bounds."""
        self._config = config
        self._pool: _AsyncPgPool | None = None

    async def on_module_init(self) -> None:
        """Create the ``asyncpg`` connection pool during module initialization."""
        try:
            asyncpg = importlib.import_module("asyncpg")
        except ImportError as error:
            raise RuntimeError(
                "Install asyncpg to use PostgresDatabase: "
                'pip install "aether-framework[postgres]"'
            ) from error
        create_pool = asyncpg.create_pool
        pool: _AsyncPgPool = await create_pool(
            self._config.dsn,
            min_size=self._config.min_pool_size,
            max_size=self._config.max_pool_size,
        )
        self._pool = pool

    async def execute(self, sql: str, params: Sequence[object] = ()) -> int:
        """Execute a SQL statement and return affected row count."""
        pool = self._require_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(sql, *params)
        return _parse_pg_rowcount(status)

    async def fetch_all(
        self, sql: str, params: Sequence[object] = ()
    ) -> list[dict[str, object]]:
        """Run a SELECT query and return rows as dictionaries."""
        pool = self._require_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(sql, *params)
        return [dict(row) for row in rows]

    async def fetch_one(
        self, sql: str, params: Sequence[object] = ()
    ) -> dict[str, object] | None:
        """Run a SELECT query and return the first row or ``None``."""
        pool = self._require_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(sql, *params)
        return dict(row) if row is not None else None

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[DatabaseAdapter]:
        """Acquire a connection and yield a transaction-scoped ``DatabaseAdapter``."""
        pool = self._require_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                yield _PostgresTransactionAdapter(conn)

    async def close(self) -> None:
        """Close the underlying ``asyncpg`` pool."""
        if self._pool is not None:
            pool = self._pool
            self._pool = None
            await pool.close()

    def _require_pool(self) -> _AsyncPgPool:
        if self._pool is None:
            raise RuntimeError("PostgresDatabase is not initialized")
        return self._pool


def _parse_pg_rowcount(status: object) -> int:
    if isinstance(status, str):
        parts = status.strip().split()
        if parts and parts[-1].isdigit():
            return int(parts[-1])
    return 0


def _select_db_adapter(
    dsn: str, driver: Literal["auto", "sqlite", "postgres"]
) -> type[SqliteDatabase] | type[PostgresDatabase]:
    if driver == "postgres":
        return PostgresDatabase
    if driver == "sqlite":
        return SqliteDatabase
    if dsn.startswith(("postgres://", "postgresql://")):
        return PostgresDatabase
    return SqliteDatabase


@Module()
class DatabaseModule:
    """Dynamic module registering a ``DatabaseAdapter`` provider."""

    @classmethod
    def for_root(
        cls,
        dsn: str = ":memory:",
        *,
        driver: Literal["auto", "sqlite", "postgres"] = "auto",
        min_pool_size: int = 1,
        max_pool_size: int = 10,
        global_module: bool = False,
    ) -> DynamicModule:
        """Configure ``DatabaseModule`` with a SQLite or PostgreSQL DSN."""
        config = DatabaseConfig(
            dsn=dsn,
            min_pool_size=min_pool_size,
            max_pool_size=max_pool_size,
        )
        impl = _select_db_adapter(dsn, driver)
        return DynamicModule(
            module=cls,
            providers=(
                Provider(provide=DatabaseConfig, use_value=config),
                impl,
                Provider(provide=DatabaseAdapter, use_existing=impl),
            ),
            exports=(DatabaseConfig, impl, DatabaseAdapter),
            global_module=global_module,
        )

    @classmethod
    def for_root_async(
        cls,
        *,
        use_factory: Callable[..., object],
        inject: Sequence[object] = (),
        driver: Literal["sqlite", "postgres"] = "sqlite",
        global_module: bool = False,
    ) -> DynamicModule:
        """Configure ``DatabaseModule`` asynchronously via a DI factory."""
        impl: type[SqliteDatabase] | type[PostgresDatabase] = (
            PostgresDatabase if driver == "postgres" else SqliteDatabase
        )
        return DynamicModule(
            module=cls,
            providers=(
                Provider(
                    provide=DatabaseConfig,
                    use_factory=use_factory,
                    inject=tuple(inject),
                ),
                impl,
                Provider(provide=DatabaseAdapter, use_existing=impl),
            ),
            exports=(DatabaseConfig, impl, DatabaseAdapter),
            global_module=global_module,
        )


__all__ = [
    "DatabaseAdapter",
    "DatabaseConfig",
    "DatabaseModule",
    "PostgresDatabase",
    "SqliteDatabase",
]
