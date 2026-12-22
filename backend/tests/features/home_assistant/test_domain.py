import unittest
from datetime import UTC, datetime

from alfheim_task.features.chores.domain.models import ChorePriority
from alfheim_task.features.home_assistant.domain import (
    AutomationRule,
    AutomationValidationError,
    CallbackType,
    OutboundCallbackConfig,
    WebhookEvent,
    WebhookEventOutcome,
    normalize_external_key,
    normalize_idempotency_key,
)


class TestHomeAssistantDomain(unittest.TestCase):
    def test_normalizes_and_validates_external_keys(self) -> None:
        self.assertEqual(
            normalize_external_key("  Vacuum.Living_Room:Bin-Full "),
            "vacuum.living_room:bin-full",
        )
        for invalid in ("", "   ", "-leading-dash", "has spaces", "bad/slash"):
            with self.assertRaises(AutomationValidationError):
                normalize_external_key(invalid)

    def test_normalizes_idempotency_key(self) -> None:
        self.assertIsNone(normalize_idempotency_key(None))
        self.assertIsNone(normalize_idempotency_key("   "))
        self.assertEqual(normalize_idempotency_key("  evt-123  "), "evt-123")
        with self.assertRaises(AutomationValidationError):
            normalize_idempotency_key("x" * 161)

    def test_outbound_callback_config_invariants(self) -> None:
        none_cfg = OutboundCallbackConfig.create(callback_type=CallbackType.NONE)
        self.assertFalse(none_cfg.is_configured)

        hook_cfg = OutboundCallbackConfig.create(
            callback_type=CallbackType.WEBHOOK,
            webhook_id="alfheim_vacuum_reset",
            payload={"zone": "living_room"},
        )
        self.assertTrue(hook_cfg.is_configured)
        self.assertEqual(hook_cfg.webhook_id, "alfheim_vacuum_reset")

        svc_cfg = OutboundCallbackConfig.create(
            callback_type=CallbackType.SERVICE,
            service_domain="Input_Boolean",
            service_name="Turn_Off",
        )
        self.assertEqual(svc_cfg.service_domain, "input_boolean")
        self.assertEqual(svc_cfg.service_name, "turn_off")

        with self.assertRaises(AutomationValidationError):
            OutboundCallbackConfig.create(callback_type=CallbackType.WEBHOOK)
        with self.assertRaises(AutomationValidationError):
            OutboundCallbackConfig.create(
                callback_type=CallbackType.WEBHOOK,
                webhook_id="../bad",
            )
        with self.assertRaises(AutomationValidationError):
            OutboundCallbackConfig.create(
                callback_type=CallbackType.SERVICE,
                service_domain="notify",
            )
        with self.assertRaises(AutomationValidationError):
            OutboundCallbackConfig(type=CallbackType.NONE, webhook_id="should_not_exist")

    def test_automation_rule_and_webhook_event_lifecycle(self) -> None:
        now = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
        rule = AutomationRule.create(
            household_slug="dobby",
            external_key="appliance.washer.finished",
            name="  Washer Finished ",
            default_title="  Hang laundry  ",
            default_priority=ChorePriority.HIGH,
            default_due_offset_minutes=60,
            created_by="alice",
            now=now,
        )
        self.assertEqual(rule.name, "Washer Finished")
        self.assertEqual(rule.default_title, "Hang laundry")
        self.assertEqual(rule.default_due_offset_minutes, 60)

        with self.assertRaises(AutomationValidationError):
            AutomationRule.create(
                household_slug="dobby",
                external_key="appliance.washer.finished",
                name="Bad offset",
                default_title="Hang laundry",
                default_due_offset_minutes=-5,
                created_by="alice",
                now=now,
            )

        event = WebhookEvent.start(
            household_slug="dobby",
            idempotency_key="evt-1",
            external_key="appliance.washer.finished",
            source="ha.washer_automation",
            payload_hash="abc123",
            received_at=now,
        )
        self.assertEqual(event.outcome, WebhookEventOutcome.PENDING)
        with self.assertRaises(AutomationValidationError):
            event.finish(outcome=WebhookEventOutcome.PENDING, processed_at=now)
        event.finish(outcome=WebhookEventOutcome.CREATED, processed_at=now, rule_id=rule.id)
        self.assertEqual(event.outcome, WebhookEventOutcome.CREATED)
        self.assertEqual(event.rule_id, rule.id)


if __name__ == "__main__":
    unittest.main()
