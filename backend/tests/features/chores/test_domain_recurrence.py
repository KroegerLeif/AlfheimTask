import unittest
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from alfheim_task.features.chores.domain import (
    Chore,
    ChoreStateError,
    ChoreStatus,
    ChoreValidationError,
    RecurrenceAnchor,
    RecurrenceRule,
    RecurrenceType,
    calculate_next_due_at,
    default_anchor_for,
)

BERLIN = ZoneInfo("Europe/Berlin")


class TestRecurrenceRuleAndCalculation(unittest.TestCase):
    def test_default_anchors_match_schedule_types(self) -> None:
        self.assertEqual(default_anchor_for(RecurrenceType.NONE), RecurrenceAnchor.DUE_AT)
        self.assertEqual(default_anchor_for(RecurrenceType.DAILY), RecurrenceAnchor.DUE_AT)
        self.assertEqual(default_anchor_for(RecurrenceType.WEEKLY), RecurrenceAnchor.DUE_AT)
        self.assertEqual(default_anchor_for(RecurrenceType.MONTHLY), RecurrenceAnchor.DUE_AT)
        self.assertEqual(
            default_anchor_for(RecurrenceType.INTERVAL_DAYS),
            RecurrenceAnchor.COMPLETED_AT,
        )

    def test_recurrence_rule_validation_rejects_invalid_combinations(self) -> None:
        with self.assertRaises(ChoreValidationError):
            RecurrenceRule.create(recurrence_type=RecurrenceType.DAILY, interval=0)

        with self.assertRaises(ChoreValidationError):
            RecurrenceRule.create(recurrence_type=RecurrenceType.NONE, interval=2)

        with self.assertRaises(ChoreValidationError):
            RecurrenceRule.create(recurrence_type=RecurrenceType.DAILY, weekdays=[0, 2])

        with self.assertRaises(ChoreValidationError):
            RecurrenceRule.create(recurrence_type=RecurrenceType.WEEKLY, weekdays=[7])

        with self.assertRaises(ChoreValidationError):
            RecurrenceRule.create(recurrence_type=RecurrenceType.WEEKLY, day_of_month=15)

        with self.assertRaises(ChoreValidationError):
            RecurrenceRule.create(recurrence_type=RecurrenceType.MONTHLY, day_of_month=32)

        rule = RecurrenceRule.create(recurrence_type=RecurrenceType.WEEKLY, weekdays=[4, 1, 4])
        self.assertEqual(rule.weekdays, (1, 4))
        self.assertEqual(rule.anchor, RecurrenceAnchor.DUE_AT)

    def test_none_recurrence_returns_none(self) -> None:
        rule = RecurrenceRule.create(recurrence_type=RecurrenceType.NONE)
        result = calculate_next_due_at(
            rule,
            current_due_at=datetime(2026, 6, 1, 8, 0, tzinfo=UTC),
            completed_at=datetime(2026, 6, 1, 9, 0, tzinfo=UTC),
            tz_name="Europe/Berlin",
        )
        self.assertIsNone(result)

    def test_daily_due_anchor_rolls_overdue_strictly_past_completion(self) -> None:
        rule = RecurrenceRule.create(recurrence_type=RecurrenceType.DAILY, interval=2)
        current_due = datetime(2026, 6, 1, 9, 0, tzinfo=BERLIN).astimezone(UTC)
        # Completed 5 days late; scheduled occurrences were Jun 3, Jun 5, Jun 7.
        completed = datetime(2026, 6, 6, 12, 0, tzinfo=BERLIN).astimezone(UTC)

        next_due = calculate_next_due_at(
            rule,
            current_due_at=current_due,
            completed_at=completed,
            tz_name="Europe/Berlin",
        )
        self.assertEqual(next_due, datetime(2026, 6, 7, 9, 0, tzinfo=BERLIN).astimezone(UTC))

    def test_daily_multi_year_overdue_fast_forwards_cleanly(self) -> None:
        rule = RecurrenceRule.create(recurrence_type=RecurrenceType.DAILY, interval=3)
        current_due = datetime(2020, 1, 1, 8, 0, tzinfo=UTC)
        completed = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)

        next_due = calculate_next_due_at(
            rule,
            current_due_at=current_due,
            completed_at=completed,
            tz_name="UTC",
        )
        assert next_due is not None
        self.assertGreater(next_due, completed)
        self.assertEqual((next_due.date() - current_due.date()).days % 3, 0)
        self.assertLessEqual((next_due - completed).days, 3)

    def test_daily_early_completion_advances_from_scheduled_due_date(self) -> None:
        rule = RecurrenceRule.create(recurrence_type=RecurrenceType.DAILY, interval=1)
        current_due = datetime(2026, 6, 10, 9, 0, tzinfo=UTC)
        completed_early = datetime(2026, 6, 9, 18, 0, tzinfo=UTC)

        next_due = calculate_next_due_at(
            rule,
            current_due_at=current_due,
            completed_at=completed_early,
            tz_name="UTC",
        )
        self.assertEqual(next_due, datetime(2026, 6, 11, 9, 0, tzinfo=UTC))

    def test_weekly_multiple_weekdays_and_interval_two(self) -> None:
        # Monday (0) and Thursday (3) every 2 weeks.
        rule = RecurrenceRule.create(
            recurrence_type=RecurrenceType.WEEKLY,
            interval=2,
            weekdays=[0, 3],
        )
        monday_due = datetime(2026, 6, 1, 18, 0, tzinfo=BERLIN).astimezone(UTC)
        same_day_completed = datetime(2026, 6, 1, 19, 0, tzinfo=BERLIN).astimezone(UTC)

        thursday_due = calculate_next_due_at(
            rule,
            current_due_at=monday_due,
            completed_at=same_day_completed,
            tz_name="Europe/Berlin",
        )
        self.assertEqual(thursday_due, datetime(2026, 6, 4, 18, 0, tzinfo=BERLIN).astimezone(UTC))

        # Completing Thursday jumps 2 weeks to Monday Jun 15.
        next_cycle_monday = calculate_next_due_at(
            rule,
            current_due_at=thursday_due,
            completed_at=datetime(2026, 6, 4, 20, 0, tzinfo=BERLIN).astimezone(UTC),
            tz_name="Europe/Berlin",
        )
        self.assertEqual(
            next_cycle_monday,
            datetime(2026, 6, 15, 18, 0, tzinfo=BERLIN).astimezone(UTC),
        )

    def test_monthly_clamps_month_end_and_handles_leap_year(self) -> None:
        rule = RecurrenceRule.create(
            recurrence_type=RecurrenceType.MONTHLY,
            interval=1,
            day_of_month=31,
        )
        jan_due = datetime(2026, 1, 31, 10, 0, tzinfo=UTC)
        feb_due = calculate_next_due_at(
            rule,
            current_due_at=jan_due,
            completed_at=datetime(2026, 1, 31, 11, 0, tzinfo=UTC),
            tz_name="UTC",
        )
        self.assertEqual(feb_due, datetime(2026, 2, 28, 10, 0, tzinfo=UTC))

        mar_due = calculate_next_due_at(
            rule,
            current_due_at=feb_due,
            completed_at=datetime(2026, 2, 28, 12, 0, tzinfo=UTC),
            tz_name="UTC",
        )
        self.assertEqual(mar_due, datetime(2026, 3, 31, 10, 0, tzinfo=UTC))

        leap_feb_due = calculate_next_due_at(
            rule,
            current_due_at=datetime(2028, 1, 31, 10, 0, tzinfo=UTC),
            completed_at=datetime(2028, 1, 31, 11, 0, tzinfo=UTC),
            tz_name="UTC",
        )
        self.assertEqual(leap_feb_due, datetime(2028, 2, 29, 10, 0, tzinfo=UTC))

    def test_interval_days_defaults_to_completed_at_and_supports_due_at_override(self) -> None:
        default_rule = RecurrenceRule.create(
            recurrence_type=RecurrenceType.INTERVAL_DAYS, interval=5
        )
        self.assertEqual(default_rule.anchor, RecurrenceAnchor.COMPLETED_AT)

        current_due = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)
        completed_late = datetime(2026, 6, 4, 15, 30, tzinfo=UTC)

        next_from_completed = calculate_next_due_at(
            default_rule,
            current_due_at=current_due,
            completed_at=completed_late,
            tz_name="UTC",
        )
        self.assertEqual(next_from_completed, datetime(2026, 6, 9, 15, 30, tzinfo=UTC))

        due_anchored_rule = RecurrenceRule.create(
            recurrence_type=RecurrenceType.INTERVAL_DAYS,
            interval=5,
            anchor=RecurrenceAnchor.DUE_AT,
        )
        next_from_due = calculate_next_due_at(
            due_anchored_rule,
            current_due_at=current_due,
            completed_at=completed_late,
            tz_name="UTC",
        )
        self.assertEqual(next_from_due, datetime(2026, 6, 6, 9, 0, tzinfo=UTC))

    def test_dst_transitions_preserve_household_wall_clock_time(self) -> None:
        rule = RecurrenceRule.create(recurrence_type=RecurrenceType.DAILY, interval=1)

        # Europe/Berlin springs forward on 2026-03-29 (CET UTC+1 -> CEST UTC+2).
        before_spring = datetime(2026, 3, 28, 9, 0, tzinfo=BERLIN).astimezone(UTC)
        self.assertEqual(before_spring.hour, 8)
        after_spring = calculate_next_due_at(
            rule,
            current_due_at=before_spring,
            completed_at=datetime(2026, 3, 28, 10, 0, tzinfo=BERLIN).astimezone(UTC),
            tz_name="Europe/Berlin",
        )
        assert after_spring is not None
        self.assertEqual(after_spring.astimezone(BERLIN).hour, 9)
        self.assertEqual(after_spring.hour, 7)

        # Europe/Berlin falls back on 2026-10-25 (CEST UTC+2 -> CET UTC+1).
        before_fall = datetime(2026, 10, 24, 9, 0, tzinfo=BERLIN).astimezone(UTC)
        self.assertEqual(before_fall.hour, 7)
        after_fall = calculate_next_due_at(
            rule,
            current_due_at=before_fall,
            completed_at=datetime(2026, 10, 24, 10, 0, tzinfo=BERLIN).astimezone(UTC),
            tz_name="Europe/Berlin",
        )
        assert after_fall is not None
        self.assertEqual(after_fall.astimezone(BERLIN).hour, 9)
        self.assertEqual(after_fall.hour, 8)

    def test_chore_lifecycle_invariants(self) -> None:
        now = datetime(2026, 6, 1, 10, 0, tzinfo=UTC)
        with self.assertRaises(ChoreValidationError):
            Chore.create(household_slug="dobby", title="   ", created_by="alice", now=now)

        chore = Chore.create(
            household_slug="dobby", title="Vacuum hall", created_by="alice", now=now
        )
        with self.assertRaises(ChoreStateError):
            chore.reopen(now=now)

        completion = chore.complete(
            completed_by="alice",
            completed_at=now,
            now=now,
            tz_name="Europe/Berlin",
            notes="Done quickly",
        )
        self.assertEqual(chore.status, ChoreStatus.COMPLETED)
        self.assertEqual(chore.completion_count, 1)
        self.assertIsNone(completion.next_due_at)

        with self.assertRaises(ChoreStateError):
            chore.complete(
                completed_by="alice",
                completed_at=now,
                now=now,
                tz_name="Europe/Berlin",
            )

        chore.archive(now=now)
        self.assertEqual(chore.status, ChoreStatus.ARCHIVED)
        with self.assertRaises(ChoreStateError):
            chore.archive(now=now)
        with self.assertRaises(ChoreStateError):
            chore.complete(
                completed_by="alice",
                completed_at=now,
                now=now,
                tz_name="Europe/Berlin",
            )

        chore.reopen(now=now)
        self.assertEqual(chore.status, ChoreStatus.OPEN)
        self.assertIsNone(chore.archived_at)


if __name__ == "__main__":
    unittest.main()
