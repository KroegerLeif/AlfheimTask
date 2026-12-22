"""Timezone-aware deterministic recurrence calculations for household chores."""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from alfheim_task.features.chores.domain.errors import ChoreValidationError

if TYPE_CHECKING:
    from alfheim_task.features.chores.domain.models import RecurrenceRule


def _combine_local_as_utc(target_date: date, wall_time: time, tz: ZoneInfo) -> datetime:
    # Preserve household wall-clock time across DST transitions before normalizing back to UTC.
    return datetime.combine(target_date, wall_time, tzinfo=tz).astimezone(UTC)


def _step_date(current_date: date, rule: RecurrenceRule, *, preferred_day: int) -> date:
    from alfheim_task.features.chores.domain.models import RecurrenceType

    if rule.type in (RecurrenceType.DAILY, RecurrenceType.INTERVAL_DAYS):
        return current_date + timedelta(days=rule.interval)

    if rule.type is RecurrenceType.WEEKLY:
        weekdays = rule.weekdays or (current_date.weekday(),)
        current_weekday = current_date.weekday()
        for weekday in weekdays:
            if weekday > current_weekday:
                return current_date + timedelta(days=weekday - current_weekday)
        current_week_monday = current_date - timedelta(days=current_weekday)
        next_cycle_monday = current_week_monday + timedelta(days=7 * rule.interval)
        return next_cycle_monday + timedelta(days=weekdays[0])

    if rule.type is RecurrenceType.MONTHLY:
        total_months = (current_date.year * 12 + (current_date.month - 1)) + rule.interval
        next_year, zero_based_month = divmod(total_months, 12)
        next_month = zero_based_month + 1
        last_day = calendar.monthrange(next_year, next_month)[1]
        return date(next_year, next_month, min(preferred_day, last_day))

    raise ChoreValidationError(f"Unsupported recurrence type: {rule.type}")


def calculate_next_due_at(
    rule: RecurrenceRule,
    *,
    current_due_at: datetime | None,
    completed_at: datetime,
    tz_name: str,
) -> datetime | None:
    """Compute the next UTC due timestamp according to the household timezone and rule."""
    from alfheim_task.features.chores.domain.models import RecurrenceAnchor, RecurrenceType

    if not rule.is_recurring:
        return None

    if completed_at.tzinfo is None or completed_at.utcoffset() is None:
        raise ChoreValidationError("completed_at must include timezone information")
    completed_at_utc = completed_at.astimezone(UTC)

    current_due_utc: datetime | None = None
    if current_due_at is not None:
        if current_due_at.tzinfo is None or current_due_at.utcoffset() is None:
            raise ChoreValidationError("current_due_at must include timezone information")
        current_due_utc = current_due_at.astimezone(UTC)

    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ChoreValidationError(f"Invalid IANA timezone: {tz_name!r}") from exc

    use_due_anchor = rule.anchor is RecurrenceAnchor.DUE_AT and current_due_utc is not None
    anchor_utc = (
        current_due_utc if use_due_anchor and current_due_utc is not None else completed_at_utc
    )
    anchor_local = anchor_utc.astimezone(tz)
    completed_local = completed_at_utc.astimezone(tz)
    wall_time = anchor_local.time()
    preferred_day = rule.day_of_month if rule.day_of_month is not None else anchor_local.day

    candidate_date = _step_date(anchor_local.date(), rule, preferred_day=preferred_day)
    candidate_utc = _combine_local_as_utc(candidate_date, wall_time, tz)

    if use_due_anchor:
        # Fast-forward multi-year overdue daily/interval schedules in O(1) before final alignment.
        if (
            rule.type in (RecurrenceType.DAILY, RecurrenceType.INTERVAL_DAYS)
            and candidate_utc <= completed_at_utc
        ):
            days_behind = (completed_local.date() - candidate_date).days
            if days_behind > 0:
                jumps = days_behind // rule.interval
                candidate_date = candidate_date + timedelta(days=jumps * rule.interval)
                candidate_utc = _combine_local_as_utc(candidate_date, wall_time, tz)

        # Roll overdue calendar chores forward so completing a late chore never leaves it overdue.
        while candidate_utc <= completed_at_utc:
            candidate_date = _step_date(candidate_date, rule, preferred_day=preferred_day)
            candidate_utc = _combine_local_as_utc(candidate_date, wall_time, tz)

    return candidate_utc
