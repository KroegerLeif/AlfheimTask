import unittest
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from alfheim_task.core.settings import Settings
from alfheim_task.entrypoints.app import create_app
from alfheim_task.features.chores.application.service import ChoreService
from alfheim_task.features.home_assistant.application import CompletionCallbackDispatcher
from tests.features.chores.fakes import (
    FixedClock,
    InMemoryChoreRepository,
    StubDatabaseManager,
)
from tests.features.home_assistant.fakes import (
    InMemoryAutomationRepository,
    RecordingHomeAssistantClient,
    make_home_assistant_service_scope,
)


def _test_settings(*, webhook_secret: str = "super-secret-ha-token") -> Settings:
    return Settings.model_validate(
        {
            "app_env": "test",
            "app_version": "0.1.0-test",
            "household_slug": "dobby",
            "tz": "Europe/Berlin",
            "api_base_path": "/api",
            "mcp_mount_path": "/mcp",
            "otel_enabled": False,
            "otel_service_name": "alfheim-task-test",
            "ha_webhook_secret": webhook_secret,
            "ha_callback_enabled": True,
        }
    )


class TestHomeAssistantApi(unittest.TestCase):
    def _build_app(
        self, *, webhook_secret: str = "super-secret-ha-token"
    ) -> tuple[
        TestClient,
        RecordingHomeAssistantClient,
        FixedClock,
    ]:
        chore_repo = InMemoryChoreRepository()
        automation_repo = InMemoryAutomationRepository()
        ha_client = RecordingHomeAssistantClient()
        clock = FixedClock(datetime(2026, 6, 1, 9, 0, tzinfo=UTC))

        ha_scope = make_home_assistant_service_scope(
            automation_repo,
            chore_repo,
            ha_client=ha_client,
            callback_enabled=True,
            clock=clock,
        )
        dispatcher = CompletionCallbackDispatcher(ha_scope)

        @asynccontextmanager
        async def wired_chore_scope() -> AsyncGenerator[ChoreService]:
            yield ChoreService(
                chore_repo,
                tz_name="Europe/Berlin",
                clock=clock,
                on_chore_completed=dispatcher.on_chore_completed,
            )

        app = create_app(
            settings=_test_settings(webhook_secret=webhook_secret),
            database=StubDatabaseManager(),
            register_otel_globals=False,
            chore_service_scope=wired_chore_scope,
            home_assistant_service_scope=ha_scope,
            ha_client=ha_client,
            callback_dispatcher=dispatcher,
        )
        return TestClient(app), ha_client, clock

    def test_webhook_auth_secret_header_bearer_fallback_and_unconfigured(self) -> None:
        unconfigured_client, _, _ = self._build_app(webhook_secret="")
        with unconfigured_client as client:
            resp = client.post(
                "/api/home-assistant/webhooks/trigger",
                json={"external_key": "vacuum.bin"},
            )
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp.json()["error"]["code"], "ha_webhook_unconfigured")

        test_client, _, _ = self._build_app(webhook_secret="top-secret-123")
        with test_client as client:
            # Missing secret -> 401
            no_secret = client.post(
                "/api/home-assistant/webhooks/trigger",
                json={"external_key": "vacuum.bin"},
            )
            self.assertEqual(no_secret.status_code, 401)
            self.assertEqual(no_secret.json()["error"]["code"], "ha_webhook_authentication_failed")

            # Wrong secret -> 401
            bad_secret = client.post(
                "/api/home-assistant/webhooks/trigger",
                headers={"X-HA-Webhook-Secret": "wrong-secret"},
                json={"external_key": "vacuum.bin"},
            )
            self.assertEqual(bad_secret.status_code, 401)

            # Valid X-HA-Webhook-Secret reaches service (404 because rule is not pre-registered)
            ok_header = client.post(
                "/api/home-assistant/webhooks/trigger",
                headers={"X-HA-Webhook-Secret": "top-secret-123"},
                json={"external_key": "vacuum.bin"},
            )
            self.assertEqual(ok_header.status_code, 404)
            self.assertEqual(ok_header.json()["error"]["code"], "automation_rule_not_found")

            # Valid Authorization: Bearer fallback also authenticates
            ok_bearer = client.post(
                "/api/home-assistant/webhooks/trigger",
                headers={"Authorization": "Bearer top-secret-123"},
                json={"external_key": "vacuum.bin"},
            )
            self.assertEqual(ok_bearer.status_code, 404)

    def test_rule_crud_webhook_trigger_idempotency_and_completion_callback(self) -> None:
        test_client, ha_client, _ = self._build_app(webhook_secret="ha-secret-xyz")
        human_headers = {"X-Forwarded-User": "alice"}
        ha_headers = {"X-HA-Webhook-Secret": "ha-secret-xyz"}

        with test_client as client:
            # Management endpoints require Variant A proxy auth
            unauth_rules = client.get("/api/home-assistant/rules")
            self.assertEqual(unauth_rules.status_code, 401)

            # Create a rule with an outbound webhook callback
            create_resp = client.post(
                "/api/home-assistant/rules",
                headers=human_headers,
                json={
                    "external_key": "vacuum.living_room.bin_full",
                    "name": "Living Room Vacuum Bin",
                    "default_title": "Empty living room vacuum",
                    "default_priority": "high",
                    "default_due_offset_minutes": 90,
                    "callback": {
                        "type": "webhook",
                        "webhook_id": "alfheim_vacuum_done",
                        "payload": {"room": "living_room"},
                    },
                },
            )
            self.assertEqual(create_resp.status_code, 201)
            rule_id = create_resp.json()["id"]

            # Dry-run test predicts creation without side effects
            dry_resp = client.post(
                f"/api/home-assistant/rules/{rule_id}/test",
                headers=human_headers,
                json={"dry_run": True},
            )
            self.assertEqual(dry_resp.status_code, 200)
            self.assertEqual(dry_resp.json()["predicted_action"], "would_create")
            self.assertIsNone(dry_resp.json()["chore"])

            # Trigger via HA webhook with Idempotency-Key header
            trigger_resp = client.post(
                "/api/home-assistant/webhooks/trigger",
                headers={**ha_headers, "Idempotency-Key": "ha-evt-001"},
                json={
                    "external_key": "vacuum.living_room.bin_full",
                    "source": "roborock_s8",
                },
            )
            self.assertEqual(trigger_resp.status_code, 200)
            body = trigger_resp.json()
            self.assertEqual(body["outcome"], "created")
            self.assertFalse(body["deduplicated"])
            chore_id = body["chore"]["id"]
            self.assertEqual(body["chore"]["created_by"], "ha:roborock_s8")

            # Exact replay deduplicates cleanly
            replay_resp = client.post(
                "/api/home-assistant/webhooks/trigger",
                headers={**ha_headers, "Idempotency-Key": "ha-evt-001"},
                json={
                    "external_key": "vacuum.living_room.bin_full",
                    "source": "roborock_s8",
                },
            )
            self.assertEqual(replay_resp.status_code, 200)
            self.assertTrue(replay_resp.json()["deduplicated"])
            self.assertEqual(replay_resp.json()["chore"]["id"], chore_id)

            # Complete the chore via REST -> schedules background callback to HA
            complete_resp = client.post(
                f"/api/chores/{chore_id}/complete",
                headers=human_headers,
                json={"notes": "Bin emptied"},
            )
            self.assertEqual(complete_resp.status_code, 200)
            self.assertEqual(complete_resp.json()["chore"]["status"], "completed")

            # Events endpoint surfaces the audit ledger
            events_resp = client.get("/api/home-assistant/events", headers=human_headers)
            self.assertEqual(events_resp.status_code, 200)
            self.assertEqual(events_resp.json()["total"], 1)

            # Update & delete rule
            patch_resp = client.patch(
                f"/api/home-assistant/rules/{rule_id}",
                headers=human_headers,
                json={"enabled": False},
            )
            self.assertEqual(patch_resp.status_code, 200)
            self.assertFalse(patch_resp.json()["enabled"])

            delete_resp = client.delete(
                f"/api/home-assistant/rules/{rule_id}",
                headers=human_headers,
            )
            self.assertEqual(delete_resp.status_code, 204)

        self.assertTrue(ha_client.closed)
        self.assertEqual(len(ha_client.webhook_calls), 1)
        self.assertEqual(ha_client.webhook_calls[0][0], "alfheim_vacuum_done")
        self.assertEqual(ha_client.webhook_calls[0][1]["room"], "living_room")


if __name__ == "__main__":
    unittest.main()
