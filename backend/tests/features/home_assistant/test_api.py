import unittest
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from alfheim_task.core.crypto import SecretCipher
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


def _test_settings(
    *,
    webhook_secret: str = "super-secret-ha-token",
    encryption_key: str = "e" * 64,
    callback_enabled: bool = True,
    api_token: str = "",
) -> Settings:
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
            "app_encryption_key": encryption_key,
            "ha_webhook_secret": webhook_secret,
            "ha_callback_enabled": callback_enabled,
            "ha_api_token": api_token,
        }
    )


class TestHomeAssistantApi(unittest.TestCase):
    def _build_app(
        self,
        *,
        webhook_secret: str = "super-secret-ha-token",
        encryption_key: str = "e" * 64,
        callback_enabled: bool = True,
        api_token: str = "",
    ) -> tuple[
        TestClient,
        RecordingHomeAssistantClient,
        FixedClock,
    ]:
        chore_repo = InMemoryChoreRepository()
        automation_repo = InMemoryAutomationRepository()
        ha_client = RecordingHomeAssistantClient()
        clock = FixedClock(datetime(2026, 6, 1, 9, 0, tzinfo=UTC))
        settings = _test_settings(
            webhook_secret=webhook_secret,
            encryption_key=encryption_key,
            callback_enabled=callback_enabled,
            api_token=api_token,
        )

        ha_scope = make_home_assistant_service_scope(
            automation_repo,
            chore_repo,
            ha_client=ha_client,
            callback_enabled=callback_enabled,
            env_base_url=settings.ha_base_url,
            env_api_token=api_token,
            env_webhook_secret=webhook_secret,
            allowed_hosts=settings.parsed_ha_allowed_hosts,
            secret_cipher=SecretCipher(encryption_key),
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
            settings=settings,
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

    def test_encrypted_settings_crud_precedence_and_never_returns_plaintext(self) -> None:
        test_client, ha_client, _ = self._build_app(
            webhook_secret="env-webhook-secret-1234",
            callback_enabled=False,
            api_token="env-api-token-1234",
        )
        human_headers = {"X-Forwarded-User": "alice"}

        with test_client as client:
            # Unauthenticated access rejected
            self.assertEqual(client.get("/api/home-assistant/settings").status_code, 401)

            initial = client.get("/api/home-assistant/settings", headers=human_headers)
            self.assertEqual(initial.status_code, 200)
            body = initial.json()
            self.assertEqual(body["base_url"], "http://homeassistant.local:8123")
            self.assertEqual(body["base_url_source"], "env")
            self.assertFalse(body["callback_enabled"])
            self.assertEqual(body["callback_enabled_source"], "env")
            self.assertTrue(body["api_token_configured"])
            self.assertEqual(body["api_token_source"], "env")
            self.assertTrue(body["webhook_secret_configured"])
            self.assertEqual(body["webhook_secret_source"], "env")
            self.assertTrue(body["encryption_available"])
            self.assertNotIn("env-api-token-1234", initial.text)
            self.assertNotIn("env-webhook-secret-1234", initial.text)

            # Save DB overrides (including encrypted secrets)
            updated = client.patch(
                "/api/home-assistant/settings",
                headers=human_headers,
                json={
                    "base_url": "http://192.168.10.42:8123/",
                    "callback_enabled": True,
                    "api_token": "db-super-secret-token-xyz",
                    "webhook_secret": "db-webhook-secret-987654",
                },
            )
            self.assertEqual(updated.status_code, 200)
            up_body = updated.json()
            self.assertEqual(up_body["base_url"], "http://192.168.10.42:8123")
            self.assertEqual(up_body["base_url_source"], "database")
            self.assertTrue(up_body["callback_enabled"])
            self.assertEqual(up_body["callback_enabled_source"], "database")
            self.assertEqual(up_body["api_token_source"], "database")
            self.assertEqual(up_body["webhook_secret_source"], "database")
            self.assertEqual(up_body["updated_by"], "alice")
            # Plaintext secrets must never be echoed back
            self.assertNotIn("db-super-secret-token-xyz", updated.text)
            self.assertNotIn("db-webhook-secret-987654", updated.text)

            # Inbound webhook immediately honors DB secret and rejects .env secret
            old_secret_resp = client.post(
                "/api/home-assistant/webhooks/trigger",
                headers={"X-HA-Webhook-Secret": "env-webhook-secret-1234"},
                json={"external_key": "vacuum.bin"},
            )
            self.assertEqual(old_secret_resp.status_code, 401)

            new_secret_resp = client.post(
                "/api/home-assistant/webhooks/trigger",
                headers={"X-HA-Webhook-Secret": "db-webhook-secret-987654"},
                json={"external_key": "vacuum.bin"},
            )
            self.assertEqual(new_secret_resp.status_code, 404)

            # Outbound callback uses live DB base_url, api_token, and callback_enabled=True
            rule_resp = client.post(
                "/api/home-assistant/rules",
                headers=human_headers,
                json={
                    "external_key": "washer.done",
                    "name": "Washer Done",
                    "default_title": "Unload washer",
                    "callback": {
                        "type": "service",
                        "service_domain": "notify",
                        "service_name": "mobile_app",
                    },
                },
            )
            self.assertEqual(rule_resp.status_code, 201)
            rule_id = rule_resp.json()["id"]
            test_resp = client.post(
                f"/api/home-assistant/rules/{rule_id}/test",
                headers=human_headers,
                json={"dry_run": False, "invoke_callback": True},
            )
            self.assertEqual(test_resp.status_code, 200)
            self.assertTrue(test_resp.json()["callback_result"]["delivered"])
            self.assertEqual(
                ha_client.call_overrides[-1],
                ("http://192.168.10.42:8123", "db-super-secret-token-xyz"),
            )

            # Clearing webhook_secret reverts only that field to .env fallback
            cleared = client.patch(
                "/api/home-assistant/settings",
                headers=human_headers,
                json={"webhook_secret": None},
            )
            self.assertEqual(cleared.status_code, 200)
            self.assertEqual(cleared.json()["webhook_secret_source"], "env")
            self.assertEqual(cleared.json()["api_token_source"], "database")

            env_secret_again = client.post(
                "/api/home-assistant/webhooks/trigger",
                headers={"X-HA-Webhook-Secret": "env-webhook-secret-1234"},
                json={"external_key": "vacuum.bin"},
            )
            self.assertEqual(env_secret_again.status_code, 404)

            # SSRF guardrails and placeholder rejection enforced on PATCH
            ssrf_resp = client.patch(
                "/api/home-assistant/settings",
                headers=human_headers,
                json={"base_url": "https://public.example.com"},
            )
            self.assertEqual(ssrf_resp.status_code, 422)

            placeholder_resp = client.patch(
                "/api/home-assistant/settings",
                headers=human_headers,
                json={"webhook_secret": "change-me"},
            )
            self.assertEqual(placeholder_resp.status_code, 422)

    def test_settings_secret_write_fails_closed_without_encryption_key(self) -> None:
        test_client, _, _ = self._build_app(
            webhook_secret="",
            encryption_key="",
            callback_enabled=False,
        )
        human_headers = {"X-Forwarded-User": "alice"}

        with test_client as client:
            initial = client.get("/api/home-assistant/settings", headers=human_headers)
            self.assertEqual(initial.status_code, 200)
            self.assertFalse(initial.json()["encryption_available"])

            # Non-secret fields still save cleanly
            ok_non_secret = client.patch(
                "/api/home-assistant/settings",
                headers=human_headers,
                json={"base_url": "http://192.168.10.50:8123"},
            )
            self.assertEqual(ok_non_secret.status_code, 200)
            self.assertEqual(ok_non_secret.json()["base_url_source"], "database")

            # Secret writes fail closed with 503
            denied = client.patch(
                "/api/home-assistant/settings",
                headers=human_headers,
                json={"webhook_secret": "very-secret-value-123456"},
            )
            self.assertEqual(denied.status_code, 503)
            self.assertEqual(denied.json()["error"]["code"], "ha_encryption_unavailable")


if __name__ == "__main__":
    unittest.main()
