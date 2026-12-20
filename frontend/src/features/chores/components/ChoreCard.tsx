"use client";

import { useTranslations } from "next-intl";
import { Check, Repeat, RotateCcw, SlidersHorizontal, User } from "lucide-react";

import type { Chore } from "@/features/chores/api/choresAdapter";
import { getDueDayDelta } from "@/features/chores/model/choreBuckets";
import { Button } from "@/shared/ui/Button";
import { Card } from "@/shared/ui/Card";
import { StatusBadge, type BadgeTone } from "@/shared/ui/Chip";

export interface ChoreCardProps {
  chore: Chore;
  compact?: boolean;
  busy?: boolean;
  onComplete: (chore: Chore) => void;
  onReopen: (chore: Chore) => void;
  onEdit: (chore: Chore) => void;
}

export function ChoreCard({
  chore,
  compact = false,
  busy = false,
  onComplete,
  onReopen,
  onEdit,
}: ChoreCardProps) {
  const tCommon = useTranslations("common");
  const tChores = useTranslations("chores");
  const tRecurrence = useTranslations("recurrence");

  const dayDelta = getDueDayDelta(chore.due_at);

  let dueLabel = tCommon("noDueDate");
  let dueTone: BadgeTone = "neutral";
  if (dayDelta !== null) {
    if (dayDelta < 0) {
      dueLabel = tCommon("overdueDays", { days: Math.abs(dayDelta) });
      dueTone = "error";
    } else if (dayDelta === 0) {
      dueLabel = tCommon("today");
      dueTone = "secondary";
    } else if (dayDelta === 1) {
      dueLabel = tCommon("tomorrow");
      dueTone = "secondary";
    } else {
      dueLabel = tCommon("dueInDays", { days: dayDelta });
      dueTone = "neutral";
    }
  }

  const recurrenceSummary = formatRecurrenceLabel(chore, tRecurrence);
  const isCompleted = chore.status === "completed";

  const priorityTone: BadgeTone =
    chore.priority === "high"
      ? "error"
      : chore.priority === "medium"
        ? "secondary"
        : "neutral";

  return (
    <Card
      tone={isCompleted ? "low" : "default"}
      interactive={!isCompleted}
      className={[
        "flex flex-col gap-3",
        compact ? "p-3.5 lg:p-4" : "sm:flex-row sm:items-center sm:justify-between gap-4",
        isCompleted ? "opacity-75" : "",
      ].join(" ")}
    >
      <div className="flex flex-col gap-1.5 min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          {/* Render user-authored chore title verbatim without translation lookup. */}
          <h3
            className={[
              "font-body text-[16px] lg:text-[17px] font-semibold leading-6 text-on-surface break-words",
              isCompleted ? "line-through text-on-surface-variant" : "",
            ].join(" ")}
          >
            {chore.title}
          </h3>
          {!isCompleted ? <StatusBadge tone={dueTone}>{dueLabel}</StatusBadge> : null}
          {chore.priority === "high" && !isCompleted ? (
            <StatusBadge tone={priorityTone} mono={false}>
              {tChores(`priority.${chore.priority}`)}
            </StatusBadge>
          ) : null}
        </div>

        {/* Render user-authored notes verbatim without translation lookup. */}
        {chore.description ? (
          <p className="font-body text-[14px] leading-5 text-on-surface-variant break-words">
            {chore.description}
          </p>
        ) : null}

        <div className="flex flex-wrap items-center gap-2 pt-0.5 text-[13px] text-on-surface-variant">
          {recurrenceSummary ? (
            <StatusBadge tone="neutral">
              <Repeat className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{recurrenceSummary}</span>
            </StatusBadge>
          ) : null}

          <span className="inline-flex items-center gap-1.5 font-body text-[13px]">
            <User className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
            <span>
              {chore.assignee
                ? tChores("card.assignedTo", { assignee: chore.assignee })
                : tChores("card.unassigned")}
            </span>
          </span>

          {chore.completion_count > 0 ? (
            <span className="font-mono text-[12px] tabular-nums opacity-80">
              {tChores("card.completedCount", { count: chore.completion_count })}
            </span>
          ) : null}
        </div>
      </div>

      <div className="flex items-center justify-end gap-2 shrink-0">
        <Button
          variant="secondary"
          size="icon"
          disabled={busy}
          aria-label={tChores("card.editDetails")}
          onClick={() => onEdit(chore)}
        >
          <SlidersHorizontal className="w-5 h-5" aria-hidden="true" />
        </Button>

        {isCompleted ? (
          <Button
            variant="secondary"
            size={compact ? "md" : "lg"}
            disabled={busy}
            onClick={() => onReopen(chore)}
          >
            <RotateCcw className="w-4 h-4" aria-hidden="true" />
            <span>{tChores("reopenAction")}</span>
          </Button>
        ) : (
          <Button
            variant="primary"
            size={compact ? "md" : "lg"}
            disabled={busy}
            onClick={() => onComplete(chore)}
          >
            <Check className="w-5 h-5" aria-hidden="true" />
            <span>{tChores("completeAction")}</span>
          </Button>
        )}
      </div>
    </Card>
  );
}

function formatRecurrenceLabel(
  chore: Chore,
  tRecurrence: ReturnType<typeof useTranslations<"recurrence">>,
): string | null {
  const { type, interval, weekdays } = chore.recurrence;
  if (type === "none") {
    return null;
  }
  if (type === "daily") {
    return interval === 1
      ? tRecurrence("everyDay")
      : tRecurrence("everyDays", { interval });
  }
  if (type === "weekly") {
    const base =
      interval === 1
        ? tRecurrence("everyWeek")
        : tRecurrence("everyWeeks", { interval });
    if (weekdays.length > 0) {
      const dayLabels = weekdays
        .map((day) => tRecurrence(`weekdays.${String(day)}` as `weekdays.${"0" | "1" | "2" | "3" | "4" | "5" | "6"}`))
        .join(", ");
      return `${base} · ${dayLabels}`;
    }
    return base;
  }
  if (type === "monthly") {
    return interval === 1
      ? tRecurrence("everyMonth")
      : tRecurrence("everyMonths", { interval });
  }
  return tRecurrence("intervalDaysSummary", { interval });
}
