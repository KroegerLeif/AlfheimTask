import unittest
from datetime import UTC, datetime
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.schema import CreateTable

from alfheim_task.core.database import Base
from alfheim_task.features.chores.domain import (
    Chore,
    ChoreCompletion,
    ChoreListFilter,
    ChoreNotFoundError,
    ChorePriority,
    RecurrenceRule,
    RecurrenceType,
)
from alfheim_task.features.chores.infrastructure import (
    models as _chores_models,  # noqa: F401 - ensure tables are registered on Base.metadata
)
from alfheim_task.features.chores.infrastructure.repository import (
    SqlAlchemyChoreRepository,
    build_chore_list_statement,
    chore_from_record,
    chore_to_record,
    completion_from_record,
    completion_to_record,
)


class TestChoreInfrastructure(unittest.IsolatedAsyncioTestCase):
    def test_metadata_registers_tables_and_deterministic_constraints(self) -> None:
        self.assertIn("chores", Base.metadata.tables)
        self.assertIn("chore_completions", Base.metadata.tables)

        chores_table = Base.metadata.tables["chores"]
        completions_table = Base.metadata.tables["chore_completions"]

        self.assertEqual(chores_table.primary_key.name, "pk_chores")
        self.assertEqual(completions_table.primary_key.name, "pk_chore_completions")

        check_names = {
            c.name for c in chores_table.constraints if c.name and c.name.startswith("ck_")
        }
        self.assertTrue(
            {
                "ck_chores_status_valid",
                "ck_chores_priority_valid",
                "ck_chores_recurrence_type_valid",
                "ck_chores_recurrence_anchor_valid",
                "ck_chores_recurrence_interval_positive",
                "ck_chores_recurrence_day_of_month_range",
                "ck_chores_completion_count_non_negative",
            }.issubset(check_names)
        )

        fk_names = {fk.name for fk in completions_table.foreign_key_constraints}
        self.assertIn("fk_chore_completions_chore_id_chores", fk_names)

        dialect = postgresql.dialect()
        chores_ddl = str(CreateTable(chores_table).compile(dialect=dialect))
        completions_ddl = str(CreateTable(completions_table).compile(dialect=dialect))
        self.assertIn("CREATE TABLE chores", chores_ddl)
        self.assertIn("CREATE TABLE chore_completions", completions_ddl)
        self.assertIn("ON DELETE CASCADE", completions_ddl)

    def test_list_statement_compiles_household_scope_and_ordering(self) -> None:
        stmt = build_chore_list_statement(
            "dobby",
            ChoreListFilter(
                assignee="alice",
                priority=ChorePriority.HIGH,
                limit=25,
                offset=5,
            ),
        )
        sql = str(stmt.compile(dialect=postgresql.dialect()))
        self.assertIn("chores.household_slug =", sql)
        self.assertIn("chores.status !=", sql)
        self.assertIn("chores.due_at ASC NULLS LAST", sql)
        self.assertIn("CASE WHEN", sql)
        self.assertIn("LIMIT", sql)
        self.assertIn("OFFSET", sql)

    def test_domain_orm_round_trip_mapping(self) -> None:
        now = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
        chore = Chore.create(
            household_slug="dobby",
            title="Take out recycling",
            description="Paper and glass",
            priority=ChorePriority.HIGH,
            assignee="alice",
            due_at=datetime(2026, 6, 2, 18, 0, tzinfo=UTC),
            recurrence=RecurrenceRule.create(
                recurrence_type=RecurrenceType.WEEKLY,
                interval=2,
                weekdays=[1, 4],
            ),
            created_by="alice",
            now=now,
        )
        record = chore_to_record(chore)
        restored = chore_from_record(record)
        self.assertEqual(restored, chore)

        completion = ChoreCompletion(
            id=uuid4(),
            chore_id=chore.id,
            household_slug="dobby",
            completed_by="alice",
            completed_at=now,
            previous_due_at=chore.due_at,
            next_due_at=datetime(2026, 6, 5, 18, 0, tzinfo=UTC),
            notes="Bins at curb",
        )
        restored_completion = completion_from_record(completion_to_record(completion))
        self.assertEqual(restored_completion, completion)

    async def test_repository_record_completion_updates_chore_and_adds_history_atomically(
        self,
    ) -> None:
        now = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
        chore = Chore.create(
            household_slug="dobby",
            title="Wash towels",
            created_by="alice",
            now=now,
        )
        existing_record = chore_to_record(chore)
        completion = chore.complete(
            completed_by="alice",
            completed_at=now,
            now=now,
            tz_name="Europe/Berlin",
        )

        execute_result = MagicMock()
        execute_result.scalar_one_or_none.return_value = existing_record

        session = AsyncMock()
        session.add = MagicMock()
        session.execute.return_value = execute_result

        repo = SqlAlchemyChoreRepository(cast(AsyncSession, session))
        persisted_chore, persisted_completion = await repo.record_completion(chore, completion)

        self.assertEqual(persisted_chore.completion_count, 1)
        self.assertEqual(persisted_completion.id, completion.id)
        session.add.assert_called_once()
        session.commit.assert_awaited_once()

    async def test_repository_update_raises_not_found_when_missing(self) -> None:
        now = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
        chore = Chore.create(
            household_slug="dobby",
            title="Missing chore",
            created_by="alice",
            now=now,
        )

        execute_result: Any = MagicMock()
        execute_result.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.execute.return_value = execute_result

        repo = SqlAlchemyChoreRepository(cast(AsyncSession, session))
        with self.assertRaises(ChoreNotFoundError):
            await repo.update(chore)


if __name__ == "__main__":
    unittest.main()
