import unittest
from datetime import UTC, datetime
from typing import cast
from unittest.mock import AsyncMock, MagicMock

from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.schema import CreateTable

from alfheim_task.core.database import Base
from alfheim_task.features.chores.infrastructure import (
    models as _chores_models,  # noqa: F401 - register chores table referenced by FK
)
from alfheim_task.features.home_assistant.domain import (
    AutomationRule,
    AutomationRuleConflictError,
    CallbackType,
    EventListFilter,
    OutboundCallbackConfig,
    RuleListFilter,
    StoredHomeAssistantSettings,
    WebhookEvent,
    WebhookEventOutcome,
)
from alfheim_task.features.home_assistant.infrastructure import (
    models as _ha_models,  # noqa: F401 - register HA tables on Base.metadata
)
from alfheim_task.features.home_assistant.infrastructure.repository import (
    SqlAlchemyAutomationRepository,
    build_event_list_statement,
    build_rule_list_statement,
    event_from_record,
    event_to_record,
    rule_from_record,
    rule_to_record,
    settings_from_record,
    settings_to_record,
)


class TestHomeAssistantInfrastructure(unittest.IsolatedAsyncioTestCase):
    def test_metadata_registers_ha_tables_constraints_and_postgres_ddl(self) -> None:
        self.assertIn("ha_automation_rules", Base.metadata.tables)
        self.assertIn("ha_webhook_events", Base.metadata.tables)
        self.assertIn("ha_integration_settings", Base.metadata.tables)

        rules_table = Base.metadata.tables["ha_automation_rules"]
        events_table = Base.metadata.tables["ha_webhook_events"]
        settings_table = Base.metadata.tables["ha_integration_settings"]

        self.assertEqual(rules_table.primary_key.name, "pk_ha_automation_rules")
        self.assertEqual(events_table.primary_key.name, "pk_ha_webhook_events")
        self.assertEqual(settings_table.primary_key.name, "pk_ha_integration_settings")

        rule_checks = {
            c.name for c in rules_table.constraints if c.name and c.name.startswith("ck_")
        }
        self.assertTrue(
            {
                "ck_ha_automation_rules_trigger_action_valid",
                "ck_ha_automation_rules_default_priority_valid",
                "ck_ha_automation_rules_default_due_offset_non_negative",
                "ck_ha_automation_rules_callback_type_valid",
                "ck_ha_automation_rules_callback_target_consistent",
                "ck_ha_automation_rules_last_callback_status_valid",
            }.issubset(rule_checks)
        )

        unique_names = {
            c.name for c in rules_table.constraints if c.name and c.name.startswith("uq_")
        }
        self.assertIn("uq_ha_automation_rules_household_external_key", unique_names)

        event_unique_names = {
            c.name for c in events_table.constraints if c.name and c.name.startswith("uq_")
        }
        self.assertIn("uq_ha_webhook_events_household_idempotency_key", event_unique_names)

        dialect = postgresql.dialect()
        rules_ddl = str(CreateTable(rules_table).compile(dialect=dialect))
        events_ddl = str(CreateTable(events_table).compile(dialect=dialect))
        settings_ddl = str(CreateTable(settings_table).compile(dialect=dialect))
        self.assertIn("CREATE TABLE ha_automation_rules", rules_ddl)
        self.assertIn("ON DELETE SET NULL", rules_ddl)
        self.assertIn("CREATE TABLE ha_webhook_events", events_ddl)
        self.assertIn("REFERENCES ha_automation_rules", events_ddl)
        self.assertIn("CREATE TABLE ha_integration_settings", settings_ddl)

    def test_list_statements_compile_household_scope_and_ordering(self) -> None:
        rule_stmt = build_rule_list_statement(
            "dobby",
            RuleListFilter(enabled=True, limit=20, offset=5),
        )
        rule_sql = str(rule_stmt.compile(dialect=postgresql.dialect()))
        self.assertIn("ha_automation_rules.household_slug =", rule_sql)
        self.assertIn("ha_automation_rules.enabled =", rule_sql)
        self.assertIn("ORDER BY ha_automation_rules.external_key ASC", rule_sql)

        event_stmt = build_event_list_statement(
            "dobby",
            EventListFilter(
                external_key="vacuum.living_room.bin_full",
                outcome=WebhookEventOutcome.CREATED,
                limit=10,
                offset=0,
            ),
        )
        event_sql = str(event_stmt.compile(dialect=postgresql.dialect()))
        self.assertIn("ha_webhook_events.household_slug =", event_sql)
        self.assertIn("ha_webhook_events.external_key =", event_sql)
        self.assertIn("ORDER BY ha_webhook_events.received_at DESC", event_sql)

    def test_domain_orm_round_trip_mapping(self) -> None:
        now = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
        rule = AutomationRule.create(
            household_slug="dobby",
            external_key="vacuum.living_room.bin_full",
            name="Living Room Vacuum",
            default_title="Empty vacuum bin",
            default_due_offset_minutes=60,
            callback=OutboundCallbackConfig.create(
                callback_type=CallbackType.SERVICE,
                service_domain="input_boolean",
                service_name="turn_off",
                payload={"entity_id": "input_boolean.vacuum_bin"},
            ),
            created_by="alice",
            now=now,
        )
        self.assertEqual(rule_from_record(rule_to_record(rule)), rule)

        event = WebhookEvent.start(
            household_slug="dobby",
            idempotency_key="evt-123",
            external_key="vacuum.living_room.bin_full",
            source="home-assistant",
            payload_hash="a" * 64,
            received_at=now,
            rule_id=rule.id,
        )
        event.finish(
            outcome=WebhookEventOutcome.CREATED,
            processed_at=now,
            rule_id=rule.id,
            detail="Created chore",
        )
        self.assertEqual(event_from_record(event_to_record(event)), event)

        stored_settings = StoredHomeAssistantSettings(
            household_slug="dobby",
            base_url="http://192.168.10.20:8123",
            callback_enabled=True,
            api_token_encrypted="enc:v1:token",
            webhook_secret_encrypted="enc:v1:secret",
            updated_by="alice",
            updated_at=now,
        )
        self.assertEqual(
            settings_from_record(settings_to_record(stored_settings)),
            stored_settings,
        )

    async def test_repository_handles_unique_conflicts_on_rule_and_event_reservation(self) -> None:
        now = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
        rule = AutomationRule.create(
            household_slug="dobby",
            external_key="vacuum.bin",
            name="Vacuum",
            default_title="Empty vacuum",
            created_by="alice",
            now=now,
        )

        session = AsyncMock()
        session.add = MagicMock()
        session.commit.side_effect = IntegrityError("INSERT", {}, Exception("duplicate key"))

        repo = SqlAlchemyAutomationRepository(cast(AsyncSession, session))
        with self.assertRaises(AutomationRuleConflictError):
            await repo.create_rule(rule)
        session.rollback.assert_awaited_once()

        # Simulate concurrent duplicate idempotency_key insert returning existing row.
        existing_event = WebhookEvent.start(
            household_slug="dobby",
            idempotency_key="evt-dup",
            external_key="vacuum.bin",
            source="home-assistant",
            payload_hash="b" * 64,
            received_at=now,
        )
        existing_record = event_to_record(existing_event)
        execute_result = MagicMock()
        execute_result.scalar_one_or_none.return_value = existing_record

        event_session = AsyncMock()
        event_session.add = MagicMock()
        event_session.commit.side_effect = IntegrityError("INSERT", {}, Exception("duplicate key"))
        event_session.execute.return_value = execute_result

        event_repo = SqlAlchemyAutomationRepository(cast(AsyncSession, event_session))
        found, created = await event_repo.reserve_event(existing_event)
        self.assertFalse(created)
        self.assertEqual(found.id, existing_event.id)
        event_session.rollback.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
