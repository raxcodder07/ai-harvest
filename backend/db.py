"""Dual-profile async database layer (SQLite WAL for `lite`, PostgreSQL for `full`)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from backend.config import Settings


class Base(DeclarativeBase):
    """Shared declarative base for all AI HARVEST ORM models."""


class DatabaseManager:
    """Manages engine lifecycle, session creation, and readiness probes."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._engine: AsyncEngine | None = None
        self._sessionmaker: async_sessionmaker[AsyncSession] | None = None

    @property
    def engine(self) -> AsyncEngine:
        if self._engine is None:
            sqlite_path: Path | None = self.settings.sqlite_file_path
            if sqlite_path is not None:
                sqlite_path.parent.mkdir(parents=True, exist_ok=True)

            connect_args: dict[str, Any] = {}
            if self.settings.is_sqlite:
                connect_args["check_same_thread"] = False

            self._engine = create_async_engine(
                self.settings.database_url,
                future=True,
                pool_pre_ping=True,
                connect_args=connect_args,
            )

            if self.settings.is_sqlite:

                @event.listens_for(self._engine.sync_engine, "connect")
                def _set_sqlite_pragmas(dbapi_conn: Any, _connection_record: Any) -> None:
                    cursor = dbapi_conn.cursor()
                    cursor.execute("PRAGMA journal_mode=WAL;")
                    cursor.execute("PRAGMA foreign_keys=ON;")
                    cursor.execute("PRAGMA busy_timeout=5000;")
                    cursor.close()

        return self._engine

    @property
    def sessionmaker(self) -> async_sessionmaker[AsyncSession]:
        if self._sessionmaker is None:
            self._sessionmaker = async_sessionmaker(
                bind=self.engine,
                class_=AsyncSession,
                expire_on_commit=False,
                autoflush=False,
            )
        return self._sessionmaker

    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        async with self.sessionmaker() as db:
            yield db

    async def ping(self) -> bool:
        """Independent readiness probe verifying the DB responds to a query."""
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def init_schema(self) -> None:
        """Ensure ORM tables exist (used by tests & fresh lite dev databases)."""
        import backend.models  # noqa: F401

        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def dispose(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._sessionmaker = None
