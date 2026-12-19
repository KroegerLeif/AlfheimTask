import unittest

from fastapi.testclient import TestClient

from alfheim_task.core.database import DatabaseReadiness
from alfheim_task.core.errors import AlfheimError
from alfheim_task.core.settings import Settings
from alfheim_task.entrypoints.app import create_app


class _StubDatabaseManager:
    def __init__(self, *, ready: bool) -> None:
        self._ready = ready
        self.disposed = False

    async def check_readiness(self, *, timeout_seconds: float | None = None) -> DatabaseReadiness:
        del timeout_seconds
        if self._ready:
            return DatabaseReadiness(ready=True, detail="ok")
        return DatabaseReadiness(ready=False, detail="unavailable")

    async def dispose(self) -> None:
        self.disposed = True


def _test_settings() -> Settings:
    return Settings.model_validate(
        {
            "app_env": "test",
            "app_version": "0.1.0-test",
            "otel_enabled": False,
            "otel_service_name": "alfheim-task-test",
        }
    )


class TestFastApiEntrypoint(unittest.TestCase):
    def test_health_endpoint_returns_200_without_auth_or_db(self) -> None:
        db = _StubDatabaseManager(ready=False)
        app = create_app(
            settings=_test_settings(),
            database=db,
            register_otel_globals=False,
        )
        with TestClient(app) as client:
            response = client.get("/health")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json(),
                {
                    "status": "ok",
                    "service": "alfheim-task-test",
                    "version": "0.1.0-test",
                    "environment": "test",
                },
            )
        self.assertTrue(db.disposed)

    def test_ready_endpoint_returns_200_when_database_is_ready(self) -> None:
        db = _StubDatabaseManager(ready=True)
        app = create_app(
            settings=_test_settings(),
            database=db,
            register_otel_globals=False,
        )
        with TestClient(app) as client:
            response = client.get("/ready")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"status": "ready", "database": "ok"})

    def test_ready_endpoint_returns_503_when_database_is_unavailable(self) -> None:
        db = _StubDatabaseManager(ready=False)
        app = create_app(
            settings=_test_settings(),
            database=db,
            register_otel_globals=False,
        )
        with TestClient(app) as client:
            response = client.get("/ready")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"status": "not_ready", "database": "unavailable"})

    def test_alfheim_error_handler_returns_structured_json_with_trace_id(self) -> None:
        db = _StubDatabaseManager(ready=True)
        app = create_app(
            settings=_test_settings(),
            database=db,
            register_otel_globals=False,
        )

        @app.get("/api/test-error")
        async def trigger_error() -> None:
            raise AlfheimError("something failed", code="demo_failure", status_code=418)

        with TestClient(app) as client:
            response = client.get("/api/test-error")
            self.assertEqual(response.status_code, 418)
            error_body = response.json()["error"]
            self.assertEqual(error_body["code"], "demo_failure")
            self.assertEqual(error_body["message"], "something failed")
            self.assertEqual(len(error_body["trace_id"]), 32)


if __name__ == "__main__":
    unittest.main()
