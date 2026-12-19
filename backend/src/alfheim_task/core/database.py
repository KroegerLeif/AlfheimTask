"""Async SQLAlchemy 2.x database engine, session factory, and metadata conventions."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

from fastapi import Request
from sqlalchemy import MetaData, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from alfheim_task.core.settings import Settings

logger = logging.getLogger(__name__)

# Deterministic names keep future Alembic autogenerate diffs portable and reversible.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(AsyncAttrs, DeclarativeBase):
    """Shared declarative ORM base for all feature models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


@dataclass(frozen=True, slots=True)
class DatabaseReadiness:
    """Sanitized result of a PostgreSQL connectivity check."""

    ready: bool
    detail: str


class DatabaseLifecycle(Protocol):
    """Minimal database readiness/teardown contract used by the ASGI entrypoint."""

    async def check_readiness(self, *, timeout_seconds: float | None = None) -> DatabaseReadiness:
        """Return whether the database currently accepts queries."""

    async def dispose(self) -> None:
        """Release underlying connection pool resources."""


class DatabaseManager:
    """Owns the async SQLAlchemy engine and session factory for a FastAPI app instance."""

    def __init__(
        self,
        settings: Settings,
        *,
        engine: AsyncEngine | None = None,
    ) -> None:
        self._settings = settings
        self._engine = engine or create_async_engine(
            settings.database_url,
            pool_pre_ping=settings.database_pool_pre_ping,
        )
        self._session_factory = async_sessionmaker(
            bind=self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        return self._session_factory

    async def check_readiness(self, *, timeout_seconds: float | None = None) -> DatabaseReadiness:
        """Verify PostgreSQL accepts queries without leaking connection secrets on failure."""
        timeout = (
            timeout_seconds
            if timeout_seconds is not None
            else self._settings.database_readiness_timeout_seconds
        )
        try:
            async with asyncio.timeout(timeout), self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            logger.warning("Database readiness check failed: %s", type(exc).__name__)
            return DatabaseReadiness(ready=False, detail="unavailable")
        return DatabaseReadiness(ready=True, detail="ok")

    async def dispose(self) -> None:
        """Close pooled connections cleanly on ASGI shutdown."""
        await self._engine.dispose()


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async SQLAlchemy session."""
    database: DatabaseManager = request.app.state.database
    async with database.session_factory() as session:
        yield session
