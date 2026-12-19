import unittest
from contextlib import asynccontextmanager
from typing import Any, cast
from unittest.mock import AsyncMock

from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from alfheim_task.core.database import (
    NAMING_CONVENTION,
    Base,
    DatabaseManager,
    DatabaseReadiness,
)
from alfheim_task.core.settings import Settings


def _make_settings() -> Settings:
    return Settings.model_validate(
        {
            "app_env": "test",
            "otel_enabled": False,
            "database_url": "postgresql+psycopg://secret_user:super_secret_pw@localhost:5432/db",
        }
    )


class _FakeEngine:
    def __init__(self, *, error: Exception | None = None) -> None:
        self._error = error
        self.executed: list[str] = []
        self.disposed = False

    @asynccontextmanager
    async def connect(self) -> Any:
        if self._error is not None:
            raise self._error
        conn = AsyncMock()

        async def _execute(stmt: Any) -> None:
            self.executed.append(str(stmt))

        conn.execute.side_effect = _execute
        yield conn

    async def dispose(self) -> None:
        self.disposed = True


class TestDatabase(unittest.IsolatedAsyncioTestCase):
    def test_base_metadata_uses_deterministic_naming_convention(self) -> None:
        self.assertEqual(Base.metadata.naming_convention, NAMING_CONVENTION)
        for key in ("ix", "uq", "ck", "fk", "pk"):
            self.assertIn(key, Base.metadata.naming_convention)

    async def test_check_readiness_succeeds_when_select_1_runs(self) -> None:
        fake_engine = _FakeEngine()
        manager = DatabaseManager(_make_settings(), engine=cast(AsyncEngine, fake_engine))

        result = await manager.check_readiness()
        self.assertEqual(result, DatabaseReadiness(ready=True, detail="ok"))
        self.assertEqual(fake_engine.executed, ["SELECT 1"])

        await manager.dispose()
        self.assertTrue(fake_engine.disposed)

    async def test_check_readiness_handles_db_error_without_leaking_credentials(self) -> None:
        error = OperationalError(
            "SELECT 1",
            {},
            Exception("connection failed for postgresql+psycopg://secret_user:super_secret_pw@db"),
        )
        fake_engine = _FakeEngine(error=error)
        manager = DatabaseManager(_make_settings(), engine=cast(AsyncEngine, fake_engine))

        result = await manager.check_readiness()
        self.assertEqual(result, DatabaseReadiness(ready=False, detail="unavailable"))
        self.assertNotIn("super_secret_pw", result.detail)

    async def test_check_readiness_handles_timeout(self) -> None:
        fake_engine = _FakeEngine(error=TimeoutError("timed out"))
        manager = DatabaseManager(_make_settings(), engine=cast(AsyncEngine, fake_engine))

        result = await manager.check_readiness(timeout_seconds=0.1)
        self.assertEqual(result, DatabaseReadiness(ready=False, detail="unavailable"))


if __name__ == "__main__":
    unittest.main()
