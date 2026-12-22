import unittest
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from alfheim_task.core.settings import Settings
from alfheim_task.entrypoints.app import create_app
from tests.features.chores.fakes import (
    FixedClock,
    InMemoryChoreRepository,
    StubDatabaseManager,
    make_chore_service_scope,
)


def _test_settings(*, api_base_path: str = "/api") -> Settings:
    return Settings.model_validate(
        {
            "app_env": "test",
            "app_version": "0.1.0-test",
            "household_slug": "dobby",
            "tz": "Europe/Berlin",
            "api_base_path": api_base_path,
            "otel_enabled": False,
            "otel_service_name": "alfheim-task-test",
        }
    )


class TestChoresApi(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = InMemoryChoreRepository()
        self.clock = FixedClock(datetime(2026, 6, 1, 8, 0, tzinfo=UTC))
        self.app = create_app(
            settings=_test_settings(),
            database=StubDatabaseManager(),
            register_otel_globals=False,
            chore_service_scope=make_chore_service_scope(self.repo, clock=self.clock),
        )
        self.headers = {"X-Forwarded-User": "alice"}

    def test_requires_authentication_by_default(self) -> None:
        with TestClient(self.app) as client:
            response = client.get("/api/chores")
            self.assertEqual(response.status_code, 401)
            error = response.json()["error"]
            self.assertEqual(error["code"], "authentication_required")
            self.assertEqual(len(error["trace_id"]), 32)

    def test_crud_complete_reopen_archive_and_history_workflow(self) -> None:
        with TestClient(self.app) as client:
            create_resp = client.post(
                "/api/chores",
                headers=self.headers,
                json={
                    "title": "Take out trash",
                    "description": "Blue bin",
                    "priority": "high",
                    "assignee": "alice",
                    "due_at": "2026-06-02T07:00:00Z",
                    "recurrence": {
                        "type": "weekly",
                        "interval": 1,
                        "weekdays": [1],
                    },
                },
            )
            self.assertEqual(create_resp.status_code, 201)
            created = create_resp.json()
            chore_id = created["id"]
            self.assertEqual(created["household_slug"], "dobby")
            self.assertEqual(created["created_by"], "alice")
            self.assertEqual(created["recurrence"]["anchor"], "due_at")

            # Partial PATCH updates priority and clears assignee while keeping description.
            patch_resp = client.patch(
                f"/api/chores/{chore_id}",
                headers={"X-Auth-Request-User": "bob"},
                json={"priority": "medium", "assignee": None},
            )
            self.assertEqual(patch_resp.status_code, 200)
            patched = patch_resp.json()
            self.assertEqual(patched["priority"], "medium")
            self.assertIsNone(patched["assignee"])
            self.assertEqual(patched["description"], "Blue bin")

            # Complete recurring chore on schedule; stays open and advances by 7 days.
            self.clock.set(datetime(2026, 6, 2, 8, 0, tzinfo=UTC))
            complete_resp = client.post(
                f"/api/chores/{chore_id}/complete",
                headers=self.headers,
                json={"notes": "Left by gate"},
            )
            self.assertEqual(complete_resp.status_code, 200)
            completed_body = complete_resp.json()
            self.assertEqual(completed_body["chore"]["status"], "open")
            self.assertEqual(completed_body["chore"]["completion_count"], 1)
            self.assertEqual(completed_body["chore"]["due_at"], "2026-06-09T07:00:00Z")
            self.assertEqual(completed_body["completion"]["notes"], "Left by gate")

            history_resp = client.get(f"/api/chores/{chore_id}/completions", headers=self.headers)
            self.assertEqual(history_resp.status_code, 200)
            self.assertEqual(len(history_resp.json()["items"]), 1)

            # Soft-archive via DELETE and verify default list exclusion.
            archive_resp = client.delete(f"/api/chores/{chore_id}", headers=self.headers)
            self.assertEqual(archive_resp.status_code, 200)
            self.assertEqual(archive_resp.json()["status"], "archived")

            list_default = client.get("/api/chores", headers=self.headers)
            self.assertEqual(list_default.status_code, 200)
            self.assertEqual(list_default.json()["total"], 0)

            list_archived = client.get(
                "/api/chores",
                headers=self.headers,
                params={"include_archived": "true"},
            )
            self.assertEqual(list_archived.status_code, 200)
            self.assertEqual(list_archived.json()["total"], 1)

            # Reopen restores open status.
            reopen_resp = client.post(f"/api/chores/{chore_id}/reopen", headers=self.headers)
            self.assertEqual(reopen_resp.status_code, 200)
            self.assertEqual(reopen_resp.json()["status"], "open")
            self.assertIsNone(reopen_resp.json()["archived_at"])

    def test_error_status_codes_and_envelopes(self) -> None:
        with TestClient(self.app) as client:
            not_found = client.get(f"/api/chores/{uuid4()}", headers=self.headers)
            self.assertEqual(not_found.status_code, 404)
            self.assertEqual(not_found.json()["error"]["code"], "chore_not_found")

            invalid_recurrence = client.post(
                "/api/chores",
                headers=self.headers,
                json={
                    "title": "Bad rule",
                    "recurrence": {"type": "daily", "weekdays": [0]},
                },
            )
            self.assertEqual(invalid_recurrence.status_code, 422)
            self.assertEqual(invalid_recurrence.json()["error"]["code"], "chore_validation_error")

            one_off = client.post(
                "/api/chores",
                headers=self.headers,
                json={"title": "Fix squeaky hinge"},
            ).json()
            first = client.post(f"/api/chores/{one_off['id']}/complete", headers=self.headers)
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first.json()["chore"]["status"], "completed")

            second = client.post(f"/api/chores/{one_off['id']}/complete", headers=self.headers)
            self.assertEqual(second.status_code, 409)
            self.assertEqual(second.json()["error"]["code"], "chore_state_conflict")

    def test_honors_custom_api_base_path_and_exposes_openapi_schema(self) -> None:
        custom_app = create_app(
            settings=_test_settings(api_base_path="/v1/api"),
            database=StubDatabaseManager(),
            register_otel_globals=False,
            chore_service_scope=make_chore_service_scope(self.repo, clock=self.clock),
        )
        with TestClient(custom_app) as client:
            response = client.get("/v1/api/chores", headers=self.headers)
            self.assertEqual(response.status_code, 200)

            openapi = client.get("/openapi.json").json()
            self.assertIn("/v1/api/chores", openapi["paths"])
            self.assertIn("/v1/api/chores/{chore_id}/complete", openapi["paths"])


if __name__ == "__main__":
    unittest.main()
