import unittest
from datetime import UTC, datetime

from alfheim_task.core.auth import AuthContext
from alfheim_task.features.chores.application import (
    ChoreService,
    CompleteChoreCommand,
    CreateChoreCommand,
    ListChoresQuery,
    UpdateChoreCommand,
)
from alfheim_task.features.chores.domain import (
    ChoreNotFoundError,
    ChorePriority,
    ChoreStateError,
    ChoreStatus,
    ChoreValidationError,
    RecurrenceRule,
    RecurrenceType,
)
from tests.features.chores.fakes import FixedClock, InMemoryChoreRepository


class TestChoreService(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.repo = InMemoryChoreRepository()
        self.clock = FixedClock(datetime(2026, 6, 1, 8, 0, tzinfo=UTC))
        self.service = ChoreService(self.repo, tz_name="Europe/Berlin", clock=self.clock)
        self.dobby_alice = AuthContext(
            household_slug="dobby",
            user_id="alice",
            auth_source="proxy_header",
        )
        self.rivendell_bob = AuthContext(
            household_slug="rivendell",
            user_id="bob",
            auth_source="proxy_header",
        )

    async def test_list_orders_by_due_asc_nulls_last_priority_then_created_at(self) -> None:
        c_no_due_low = await self.service.create_chore(
            self.dobby_alice,
            CreateChoreCommand(title="No due low", priority=ChorePriority.LOW),
        )
        self.clock.advance(minutes=1)
        c_no_due_high = await self.service.create_chore(
            self.dobby_alice,
            CreateChoreCommand(title="No due high", priority=ChorePriority.HIGH),
        )
        self.clock.advance(minutes=1)
        c_due_later = await self.service.create_chore(
            self.dobby_alice,
            CreateChoreCommand(
                title="Due later",
                priority=ChorePriority.HIGH,
                due_at=datetime(2026, 6, 3, 9, 0, tzinfo=UTC),
            ),
        )
        self.clock.advance(minutes=1)
        c_due_soon_medium = await self.service.create_chore(
            self.dobby_alice,
            CreateChoreCommand(
                title="Due soon medium",
                priority=ChorePriority.MEDIUM,
                due_at=datetime(2026, 6, 2, 9, 0, tzinfo=UTC),
            ),
        )
        self.clock.advance(minutes=1)
        c_due_soon_high = await self.service.create_chore(
            self.dobby_alice,
            CreateChoreCommand(
                title="Due soon high",
                priority=ChorePriority.HIGH,
                due_at=datetime(2026, 6, 2, 9, 0, tzinfo=UTC),
            ),
        )

        result = await self.service.list_chores(self.dobby_alice)
        self.assertEqual(result.total, 5)
        self.assertEqual(result.limit, 50)
        self.assertEqual(result.offset, 0)
        self.assertEqual(
            [item.id for item in result.items],
            [
                c_due_soon_high.id,
                c_due_soon_medium.id,
                c_due_later.id,
                c_no_due_high.id,
                c_no_due_low.id,
            ],
        )

    async def test_household_isolation_blocks_cross_household_access(self) -> None:
        created = await self.service.create_chore(
            self.dobby_alice,
            CreateChoreCommand(title="Clean kitchen"),
        )

        listed = await self.service.list_chores(self.rivendell_bob)
        self.assertEqual(listed.total, 0)
        self.assertEqual(listed.items, [])

        with self.assertRaises(ChoreNotFoundError):
            await self.service.get_chore(self.rivendell_bob, created.id)
        with self.assertRaises(ChoreNotFoundError):
            await self.service.update_chore(
                self.rivendell_bob,
                created.id,
                UpdateChoreCommand(title="Tampered"),
            )
        with self.assertRaises(ChoreNotFoundError):
            await self.service.complete_chore(self.rivendell_bob, created.id)
        with self.assertRaises(ChoreNotFoundError):
            await self.service.archive_chore(self.rivendell_bob, created.id)
        with self.assertRaises(ChoreNotFoundError):
            await self.service.list_completions(self.rivendell_bob, created.id)

    async def test_recurring_completion_advances_due_and_records_history(self) -> None:
        chore = await self.service.create_chore(
            self.dobby_alice,
            CreateChoreCommand(
                title="Water plants",
                assignee="alice",
                due_at=datetime(2026, 6, 1, 9, 0, tzinfo=UTC),
                recurrence=RecurrenceRule.create(
                    recurrence_type=RecurrenceType.INTERVAL_DAYS,
                    interval=4,
                ),
            ),
        )

        self.clock.advance(days=1, hours=2)
        first = await self.service.complete_chore(
            self.dobby_alice,
            chore.id,
            CompleteChoreCommand(notes="Watered balcony too"),
        )
        self.assertEqual(first.chore.status, ChoreStatus.OPEN)
        self.assertEqual(first.chore.completion_count, 1)
        self.assertEqual(first.completion.previous_due_at, datetime(2026, 6, 1, 9, 0, tzinfo=UTC))
        self.assertEqual(first.completion.next_due_at, datetime(2026, 6, 6, 10, 0, tzinfo=UTC))
        self.assertEqual(first.chore.due_at, datetime(2026, 6, 6, 10, 0, tzinfo=UTC))

        self.clock.advance(days=4)
        second = await self.service.complete_chore(self.dobby_alice, chore.id)
        self.assertEqual(second.chore.completion_count, 2)

        history = await self.service.list_completions(self.dobby_alice, chore.id)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0].id, second.completion.id)
        self.assertEqual(history[1].id, first.completion.id)
        self.assertEqual(history[1].notes, "Watered balcony too")

    async def test_partial_update_and_archive_reopen_lifecycle(self) -> None:
        chore = await self.service.create_chore(
            self.dobby_alice,
            CreateChoreCommand(
                title="Empty dishwasher",
                description="Top and bottom rack",
                assignee="alice",
                due_at=datetime(2026, 6, 2, 18, 0, tzinfo=UTC),
            ),
        )

        self.clock.advance(minutes=15)
        updated = await self.service.update_chore(
            self.dobby_alice,
            chore.id,
            UpdateChoreCommand(assignee=None, priority=ChorePriority.HIGH),
        )
        self.assertEqual(updated.title, "Empty dishwasher")
        self.assertEqual(updated.description, "Top and bottom rack")
        self.assertIsNone(updated.assignee)
        self.assertEqual(updated.priority, ChorePriority.HIGH)

        archived = await self.service.archive_chore(self.dobby_alice, chore.id)
        self.assertEqual(archived.status, ChoreStatus.ARCHIVED)
        self.assertIsNotNone(archived.archived_at)

        # Excluded from default list, visible with include_archived=True.
        default_list = await self.service.list_chores(self.dobby_alice)
        self.assertEqual(default_list.total, 0)
        with_archived = await self.service.list_chores(
            self.dobby_alice,
            ListChoresQuery(include_archived=True),
        )
        self.assertEqual(with_archived.total, 1)

        with self.assertRaises(ChoreStateError):
            await self.service.update_chore(
                self.dobby_alice,
                chore.id,
                UpdateChoreCommand(title="Should fail while archived"),
            )

        reopened = await self.service.reopen_chore(self.dobby_alice, chore.id)
        self.assertEqual(reopened.status, ChoreStatus.OPEN)
        self.assertIsNone(reopened.archived_at)

    async def test_list_query_validation(self) -> None:
        with self.assertRaises(ChoreValidationError):
            await self.service.list_chores(self.dobby_alice, ListChoresQuery(limit=0))
        with self.assertRaises(ChoreValidationError):
            await self.service.list_chores(self.dobby_alice, ListChoresQuery(limit=201))
        with self.assertRaises(ChoreValidationError):
            await self.service.list_chores(self.dobby_alice, ListChoresQuery(offset=-1))
        with self.assertRaises(ChoreValidationError):
            await self.service.list_chores(
                self.dobby_alice,
                ListChoresQuery(
                    due_after=datetime(2026, 6, 10, 0, 0, tzinfo=UTC),
                    due_before=datetime(2026, 6, 1, 0, 0, tzinfo=UTC),
                ),
            )

    async def test_complete_chore_invokes_hook_after_commit_and_isolates_errors(self) -> None:
        observed: list[tuple[str, str]] = []

        async def failing_hook(auth: AuthContext, result: object) -> None:
            observed.append((auth.household_slug, auth.user_id))
            raise RuntimeError("home assistant unreachable")

        hooked_service = ChoreService(
            self.repo,
            tz_name="Europe/Berlin",
            clock=self.clock,
            on_chore_completed=failing_hook,
        )
        chore = await hooked_service.create_chore(
            self.dobby_alice,
            CreateChoreCommand(title="Empty vacuum bin"),
        )
        with self.assertLogs("alfheim_task.features.chores.application.service", level="ERROR"):
            completed = await hooked_service.complete_chore(self.dobby_alice, chore.id)

        self.assertEqual(completed.chore.status, ChoreStatus.COMPLETED)
        self.assertEqual(completed.chore.completion_count, 1)
        self.assertEqual(observed, [("dobby", "alice")])


if __name__ == "__main__":
    unittest.main()
