import unittest
from datetime import UTC, datetime, timedelta

from alfheim_task.core.auth import AuthContext
from alfheim_task.core.home_assistant import HomeAssistantDeliveryResult
from alfheim_task.features.chores.application.service import ChoreService
from alfheim_task.features.chores.domain.models import ChorePriority, ChoreStatus
from alfheim_task.features.home_assistant.application import (
    CompletionCallbackDispatcher,
    CreateRuleCommand,
    HomeAssistantService,
    InboundTriggerCommand,
    TestRuleCommand,
    UpdateRuleCommand,
)
from alfheim_task.features.home_assistant.domain import (
    AutomationRuleNotFoundError,
    CallbackStatus,
    CallbackType,
    OutboundCallbackConfig,
    TriggerAction,
    WebhookEventOutcome,
    WebhookHouseholdMismatchError,
    WebhookIdempotencyConflictError,
)
from tests.features.chores.fakes import FixedClock, InMemoryChoreRepository
from tests.features.home_assistant.fakes import (
    InMemoryAutomationRepository,
    RecordingHomeAssistantClient,
    make_home_assistant_service_scope,
)


class TestHomeAssistantService(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.clock = FixedClock(datetime(2026, 6, 1, 9, 0, tzinfo=UTC))
        self.chore_repo = InMemoryChoreRepository()
        self.automation_repo = InMemoryAutomationRepository()
        self.ha_client = RecordingHomeAssistantClient()
        self.chore_service = ChoreService(
            self.chore_repo,
            tz_name="Europe/Berlin",
            clock=self.clock,
        )
        self.service = HomeAssistantService(
            self.automation_repo,
            self.chore_service,
            ha_client=self.ha_client,
            callback_enabled=True,
            allow_auto_create_rules=False,
            clock=self.clock,
        )
        self.human_auth = AuthContext(
            household_slug="dobby",
            user_id="alice",
            auth_source="proxy_header",
        )
        self.webhook_auth = AuthContext(
            household_slug="dobby",
            user_id="ha:home-assistant",
            auth_source="ha_webhook",
        )

    async def test_unknown_external_key_rejected_by_default_and_recorded(self) -> None:
        with self.assertRaises(AutomationRuleNotFoundError):
            await self.service.process_inbound_trigger(
                self.webhook_auth,
                InboundTriggerCommand(
                    external_key="vacuum.typo_key",
                    idempotency_key="evt-unknown-1",
                    title="Empty bin",
                    allow_auto_create=True,
                ),
            )

        events = await self.service.list_events(self.human_auth)
        self.assertEqual(events.total, 1)
        self.assertEqual(events.items[0].outcome, WebhookEventOutcome.FAILED)

    async def test_auto_create_allowed_only_when_both_server_and_payload_opt_in(self) -> None:
        auto_service = HomeAssistantService(
            self.automation_repo,
            self.chore_service,
            ha_client=self.ha_client,
            allow_auto_create_rules=True,
            clock=self.clock,
        )
        result = await auto_service.process_inbound_trigger(
            self.webhook_auth,
            InboundTriggerCommand(
                external_key="appliance.dryer.finished",
                idempotency_key="evt-auto-1",
                title="Fold dryer laundry",
                priority=ChorePriority.HIGH,
                due_in_minutes=45,
                allow_auto_create=True,
            ),
        )
        self.assertFalse(result.deduplicated)
        self.assertEqual(result.event.outcome, WebhookEventOutcome.CREATED)
        assert result.chore is not None
        self.assertEqual(result.chore.title, "Fold dryer laundry")
        self.assertEqual(result.chore.due_at, datetime(2026, 6, 1, 9, 45, tzinfo=UTC))

    async def test_idempotent_trigger_creates_deduplicates_updates_and_reopens(self) -> None:
        rule = await self.service.create_rule(
            self.human_auth,
            CreateRuleCommand(
                external_key="vacuum.living_room.bin_full",
                name="Living Room Vacuum Bin",
                default_title="Empty living room vacuum dustbin",
                default_priority=ChorePriority.HIGH,
                default_due_offset_minutes=120,
            ),
        )

        # 1. First trigger creates the chore and links it to the rule.
        first = await self.service.process_inbound_trigger(
            self.webhook_auth,
            InboundTriggerCommand(
                external_key="vacuum.living_room.bin_full",
                idempotency_key="evt-vac-1",
                source="ha.vacuum",
            ),
        )
        self.assertFalse(first.deduplicated)
        self.assertEqual(first.event.outcome, WebhookEventOutcome.CREATED)
        assert first.chore is not None
        chore_id = first.chore.id
        self.assertEqual(first.chore.due_at, datetime(2026, 6, 1, 11, 0, tzinfo=UTC))

        # 2. Exact replay with same idempotency key deduplicates without mutating chore.
        replay = await self.service.process_inbound_trigger(
            self.webhook_auth,
            InboundTriggerCommand(
                external_key="vacuum.living_room.bin_full",
                idempotency_key="evt-vac-1",
                source="ha.vacuum",
            ),
        )
        self.assertTrue(replay.deduplicated)
        self.assertEqual(replay.event.id, first.event.id)
        assert replay.chore is not None
        self.assertEqual(replay.chore.id, chore_id)

        # 3. Reusing the same idempotency_key with a different payload raises 409 conflict.
        with self.assertRaises(WebhookIdempotencyConflictError):
            await self.service.process_inbound_trigger(
                self.webhook_auth,
                InboundTriggerCommand(
                    external_key="vacuum.living_room.bin_full",
                    idempotency_key="evt-vac-1",
                    title="Different payload",
                ),
            )

        # 4. New event while chore is still open does not create a duplicate (noop).
        second = await self.service.process_inbound_trigger(
            self.webhook_auth,
            InboundTriggerCommand(
                external_key="vacuum.living_room.bin_full",
                idempotency_key="evt-vac-2",
            ),
        )
        self.assertEqual(second.event.outcome, WebhookEventOutcome.NOOP)
        chores_list = await self.chore_service.list_chores(self.human_auth)
        self.assertEqual(chores_list.total, 1)

        # 5. New event with update_if_open=True updates existing open chore in place.
        updated = await self.service.process_inbound_trigger(
            self.webhook_auth,
            InboundTriggerCommand(
                external_key="vacuum.living_room.bin_full",
                idempotency_key="evt-vac-3",
                description="Bin at 100%",
                update_if_open=True,
            ),
        )
        self.assertEqual(updated.event.outcome, WebhookEventOutcome.UPDATED)
        assert updated.chore is not None
        self.assertEqual(updated.chore.description, "Bin at 100%")

        # 6. Complete the chore, advance clock, trigger again -> reopens linked chore!
        await self.chore_service.complete_chore(self.human_auth, chore_id)
        self.clock.advance(days=3)
        reopened = await self.service.process_inbound_trigger(
            self.webhook_auth,
            InboundTriggerCommand(
                external_key="vacuum.living_room.bin_full",
                idempotency_key="evt-vac-4",
            ),
        )
        self.assertEqual(reopened.event.outcome, WebhookEventOutcome.REOPENED)
        assert reopened.chore is not None
        self.assertEqual(reopened.chore.id, chore_id)
        self.assertEqual(reopened.chore.status, ChoreStatus.OPEN)
        self.assertEqual(
            reopened.chore.due_at,
            self.clock() + timedelta(minutes=120),
        )

        # 7. Disabled rule skips cleanly.
        await self.service.update_rule(
            self.human_auth,
            rule.id,
            UpdateRuleCommand(enabled=False),
        )
        skipped = await self.service.process_inbound_trigger(
            self.webhook_auth,
            InboundTriggerCommand(
                external_key="vacuum.living_room.bin_full",
                idempotency_key="evt-vac-5",
            ),
        )
        self.assertEqual(skipped.event.outcome, WebhookEventOutcome.SKIPPED)

    async def test_household_mismatch_is_rejected(self) -> None:
        with self.assertRaises(WebhookHouseholdMismatchError):
            await self.service.process_inbound_trigger(
                self.webhook_auth,
                InboundTriggerCommand(
                    external_key="vacuum.living_room.bin_full",
                    household_slug="other-household",
                ),
            )

    async def test_reopen_only_rule_skips_when_unlinked(self) -> None:
        await self.service.create_rule(
            self.human_auth,
            CreateRuleCommand(
                external_key="plant.moisture.low",
                name="Water plants",
                default_title="Water living room plants",
                trigger_action=TriggerAction.REOPEN_ONLY,
            ),
        )
        result = await self.service.process_inbound_trigger(
            self.webhook_auth,
            InboundTriggerCommand(external_key="plant.moisture.low"),
        )
        self.assertEqual(result.event.outcome, WebhookEventOutcome.SKIPPED)
        self.assertIsNone(result.chore)

    async def test_dry_run_and_live_rule_test(self) -> None:
        rule = await self.service.create_rule(
            self.human_auth,
            CreateRuleCommand(
                external_key="appliance.washer.finished",
                name="Washer Finished",
                default_title="Unload washing machine",
                callback=OutboundCallbackConfig.create(
                    callback_type=CallbackType.WEBHOOK,
                    webhook_id="alfheim_washer_ack",
                ),
            ),
        )

        dry = await self.service.test_rule(
            self.human_auth,
            rule.id,
            TestRuleCommand(dry_run=True, invoke_callback=True),
        )
        self.assertTrue(dry.dry_run)
        self.assertEqual(dry.predicted_action, "would_create")
        self.assertIsNone(dry.chore)
        self.assertEqual(len(self.ha_client.webhook_calls), 0)

        live = await self.service.test_rule(
            self.human_auth,
            rule.id,
            TestRuleCommand(dry_run=False, invoke_callback=True),
        )
        self.assertFalse(live.dry_run)
        self.assertIsNotNone(live.chore)
        self.assertIsNotNone(live.callback_result)
        assert live.callback_result is not None
        self.assertTrue(live.callback_result.delivered)
        self.assertEqual(len(self.ha_client.webhook_calls), 1)
        self.assertEqual(self.ha_client.webhook_calls[0][0], "alfheim_washer_ack")

    async def test_background_completion_dispatcher_delivers_and_isolates_failures(self) -> None:
        failing_client = RecordingHomeAssistantClient(
            result=HomeAssistantDeliveryResult(
                delivered=False,
                outcome="failed",
                attempts=3,
                status_code=503,
                error="HTTP 503",
            )
        )
        ha_scope = make_home_assistant_service_scope(
            self.automation_repo,
            self.chore_repo,
            ha_client=failing_client,
            callback_enabled=True,
            clock=self.clock,
        )
        dispatcher = CompletionCallbackDispatcher(ha_scope)
        hooked_chore_service = ChoreService(
            self.chore_repo,
            tz_name="Europe/Berlin",
            clock=self.clock,
            on_chore_completed=dispatcher.on_chore_completed,
        )

        async with ha_scope() as ha_service:
            rule = await ha_service.create_rule(
                self.human_auth,
                CreateRuleCommand(
                    external_key="vacuum.kitchen.bin_full",
                    name="Kitchen Vacuum Bin",
                    default_title="Empty kitchen vacuum",
                    callback=OutboundCallbackConfig.create(
                        callback_type=CallbackType.SERVICE,
                        service_domain="input_boolean",
                        service_name="turn_off",
                        payload={"entity_id": "input_boolean.kitchen_vacuum_bin"},
                    ),
                ),
            )
            triggered = await ha_service.process_inbound_trigger(
                self.webhook_auth,
                InboundTriggerCommand(external_key="vacuum.kitchen.bin_full"),
            )
            assert triggered.chore is not None
            chore_id = triggered.chore.id

        # Completing the chore succeeds immediately even though HA returns HTTP 503.
        completed = await hooked_chore_service.complete_chore(self.human_auth, chore_id)
        self.assertEqual(completed.chore.status, ChoreStatus.COMPLETED)

        await dispatcher.drain(timeout_seconds=2.0)

        self.assertEqual(len(failing_client.service_calls), 1)
        domain, svc_name, payload = failing_client.service_calls[0]
        self.assertEqual((domain, svc_name), ("input_boolean", "turn_off"))
        self.assertEqual(payload["entity_id"], "input_boolean.kitchen_vacuum_bin")
        self.assertEqual(payload["chore_id"], str(chore_id))
        self.assertEqual(payload["event"], "chore_completed")

        updated_rule = await self.automation_repo.get_rule_by_id("dobby", rule.id)
        assert updated_rule is not None
        self.assertEqual(updated_rule.last_callback_status, CallbackStatus.FAILED)


if __name__ == "__main__":
    unittest.main()
