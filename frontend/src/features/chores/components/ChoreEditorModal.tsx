"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { Archive, Minus, Plus } from "lucide-react";

import type {
  Chore,
  ChoreCreate,
  ChorePriority,
  ChoreUpdate,
  RecurrenceAnchor,
  RecurrenceRuleInput,
  RecurrenceType,
} from "@/features/chores/api/choresAdapter";
import { Button } from "@/shared/ui/Button";
import { FilterChip } from "@/shared/ui/Chip";
import { Modal } from "@/shared/ui/Modal";

export interface ChoreEditorModalProps {
  open: boolean;
  chore: Chore | null;
  knownAssignees: string[];
  busy?: boolean;
  onClose: () => void;
  onCreate: (payload: ChoreCreate) => Promise<void>;
  onUpdate: (choreId: string, payload: ChoreUpdate) => Promise<void>;
  onArchive?: (choreId: string) => Promise<void>;
}

const PRIORITIES: readonly ChorePriority[] = ["low", "medium", "high"];
const RECURRENCE_TYPES: readonly RecurrenceType[] = [
  "none",
  "daily",
  "weekly",
  "monthly",
  "interval_days",
];
const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6] as const;

function toDateTimeLocalValue(isoString: string | null | undefined): string {
  if (!isoString) {
    return "";
  }
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function ChoreEditorModal({
  open,
  chore,
  knownAssignees,
  busy = false,
  onClose,
  onCreate,
  onUpdate,
  onArchive,
}: ChoreEditorModalProps) {
  const tCommon = useTranslations("common");
  const tChores = useTranslations("chores");
  const tRecurrence = useTranslations("recurrence");

  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState<ChorePriority>("medium");
  const [assignee, setAssignee] = useState("");
  const [dueLocal, setDueLocal] = useState("");
  const [recurrenceType, setRecurrenceType] = useState<RecurrenceType>("none");
  const [interval, setInterval] = useState(1);
  const [weekdays, setWeekdays] = useState<number[]>([]);
  const [dayOfMonth, setDayOfMonth] = useState<string>("");
  const [anchor, setAnchor] = useState<RecurrenceAnchor>("due_at");
  const [validationError, setValidationError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    setValidationError(null);
    if (chore) {
      setTitle(chore.title);
      setDescription(chore.description ?? "");
      setPriority(chore.priority);
      setAssignee(chore.assignee ?? "");
      setDueLocal(toDateTimeLocalValue(chore.due_at));
      setRecurrenceType(chore.recurrence.type);
      setInterval(chore.recurrence.interval);
      setWeekdays([...chore.recurrence.weekdays]);
      setDayOfMonth(
        chore.recurrence.day_of_month !== null ? String(chore.recurrence.day_of_month) : "",
      );
      setAnchor(chore.recurrence.anchor);
    } else {
      setTitle("");
      setDescription("");
      setPriority("medium");
      setAssignee("");
      setDueLocal("");
      setRecurrenceType("none");
      setInterval(1);
      setWeekdays([]);
      setDayOfMonth("");
      setAnchor("due_at");
    }
  }, [open, chore]);

  function toggleWeekday(day: number) {
    setWeekdays((prev) =>
      prev.includes(day) ? prev.filter((item) => item !== day) : [...prev, day].sort((a, b) => a - b),
    );
  }

  function handleRecurrenceTypeChange(nextType: RecurrenceType) {
    setRecurrenceType(nextType);
    if (nextType === "none") {
      setInterval(1);
      setWeekdays([]);
      setDayOfMonth("");
      setAnchor("due_at");
    } else if (nextType === "interval_days") {
      setAnchor("completed_at");
      setWeekdays([]);
      setDayOfMonth("");
    } else if (nextType !== "weekly") {
      setWeekdays([]);
    }
  }

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    const trimmedTitle = title.trim();
    if (!trimmedTitle) {
      setValidationError(tChores("form.titleRequired"));
      return;
    }

    const parsedDueAt = dueLocal ? new Date(dueLocal).toISOString() : null;
    const parsedDayOfMonth =
      recurrenceType === "monthly" && dayOfMonth.trim()
        ? Math.min(31, Math.max(1, Number.parseInt(dayOfMonth, 10) || 1))
        : null;

    const recurrence: RecurrenceRuleInput =
      recurrenceType === "none"
        ? { type: "none", interval: 1, weekdays: [], day_of_month: null, anchor: "due_at" }
        : {
            type: recurrenceType,
            interval: Math.max(1, interval),
            weekdays: recurrenceType === "weekly" ? weekdays : [],
            day_of_month: recurrenceType === "monthly" ? parsedDayOfMonth : null,
            anchor,
          };

    setValidationError(null);
    if (chore) {
      await onUpdate(chore.id, {
        title: trimmedTitle,
        description: description.trim() || null,
        priority,
        assignee: assignee.trim() || null,
        due_at: parsedDueAt,
        recurrence,
      });
    } else {
      await onCreate({
        title: trimmedTitle,
        description: description.trim() || null,
        priority,
        assignee: assignee.trim() || null,
        due_at: parsedDueAt,
        recurrence,
      });
    }
  }

  return (
    <Modal
      open={open}
      title={chore ? tChores("editChore") : tChores("createChore")}
      closeLabel={tCommon("close")}
      onClose={onClose}
      footer={
        <div className="flex flex-wrap items-center justify-between gap-3 w-full">
          <div>
            {chore && onArchive ? (
              <Button
                variant="danger"
                size="md"
                disabled={busy}
                onClick={() => void onArchive(chore.id)}
              >
                <Archive className="w-4 h-4" aria-hidden="true" />
                <span>{tChores("archiveAction")}</span>
              </Button>
            ) : null}
          </div>
          <div className="flex items-center gap-2.5">
            <Button variant="secondary" size="md" disabled={busy} onClick={onClose}>
              {tCommon("cancel")}
            </Button>
            <Button
              variant="primary"
              size="md"
              type="submit"
              form="chore-editor-form"
              disabled={busy}
            >
              {tChores("form.saveChore")}
            </Button>
          </div>
        </div>
      }
    >
      <form id="chore-editor-form" onSubmit={(event) => void handleSubmit(event)} className="flex flex-col gap-4">
        {validationError ? (
          <p role="alert" className="rounded-[12px] bg-error-container text-on-error-container px-3.5 py-2.5 text-[14px]">
            {validationError}
          </p>
        ) : null}

        <label className="flex flex-col gap-1.5">
          <span className="text-[14px] font-semibold text-on-surface">
            {tChores("form.titleLabel")}
          </span>
          <input
            type="text"
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder={tChores("form.titlePlaceholder")}
            maxLength={200}
            required
            className="min-h-[48px] px-4 rounded-[14px] bg-surface-container text-on-surface placeholder:text-on-surface-variant border border-outline-variant focus:border-primary focus:outline-none text-[16px]"
          />
        </label>

        <label className="flex flex-col gap-1.5">
          <span className="text-[14px] font-semibold text-on-surface">
            {tChores("form.descriptionLabel")}
          </span>
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            placeholder={tChores("form.descriptionPlaceholder")}
            rows={2}
            className="px-4 py-3 rounded-[14px] bg-surface-container text-on-surface placeholder:text-on-surface-variant border border-outline-variant focus:border-primary focus:outline-none text-[15px]"
          />
        </label>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="flex flex-col gap-1.5">
            <span className="text-[14px] font-semibold text-on-surface">
              {tChores("form.assigneeLabel")}
            </span>
            <input
              type="text"
              list="known-assignees-list"
              value={assignee}
              onChange={(event) => setAssignee(event.target.value)}
              placeholder={tChores("form.assigneePlaceholder")}
              maxLength={100}
              className="min-h-[48px] px-4 rounded-[14px] bg-surface-container text-on-surface placeholder:text-on-surface-variant border border-outline-variant focus:border-primary focus:outline-none text-[15px]"
            />
            <datalist id="known-assignees-list">
              {knownAssignees.map((member) => (
                <option key={member} value={member} />
              ))}
            </datalist>
          </label>

          <label className="flex flex-col gap-1.5">
            <span className="text-[14px] font-semibold text-on-surface">
              {tChores("form.dueAtLabel")}
            </span>
            <input
              type="datetime-local"
              value={dueLocal}
              onChange={(event) => setDueLocal(event.target.value)}
              className="min-h-[48px] px-4 rounded-[14px] bg-surface-container text-on-surface border border-outline-variant focus:border-primary focus:outline-none font-mono text-[14px]"
            />
          </label>
        </div>

        <fieldset className="flex flex-col gap-2">
          <legend className="text-[14px] font-semibold text-on-surface mb-1">
            {tChores("form.priorityLabel")}
          </legend>
          <div className="flex flex-wrap gap-2">
            {PRIORITIES.map((item) => (
              <FilterChip
                key={item}
                selected={priority === item}
                onClick={() => setPriority(item)}
              >
                {tChores(`priority.${item}`)}
              </FilterChip>
            ))}
          </div>
        </fieldset>

        <fieldset className="flex flex-col gap-3 rounded-[16px] bg-surface-container p-4 border border-outline-variant">
          <legend className="text-[14px] font-semibold text-on-surface px-1">
            {tChores("form.recurrenceSection")}
          </legend>

          <div className="flex flex-wrap gap-2">
            {RECURRENCE_TYPES.map((typeOption) => (
              <FilterChip
                key={typeOption}
                selected={recurrenceType === typeOption}
                onClick={() => handleRecurrenceTypeChange(typeOption)}
              >
                {tRecurrence(typeOption)}
              </FilterChip>
            ))}
          </div>

          {recurrenceType !== "none" ? (
            <div className="flex flex-col gap-3 pt-1">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="text-[14px] font-medium text-on-surface-variant">
                  {tRecurrence("intervalLabel")}
                </span>
                <div className="inline-flex items-center gap-2">
                  <Button
                    variant="secondary"
                    size="icon"
                    className="w-[44px] h-[44px]"
                    aria-label="-"
                    onClick={() => setInterval((prev) => Math.max(1, prev - 1))}
                  >
                    <Minus className="w-4 h-4" aria-hidden="true" />
                  </Button>
                  <span className="min-w-[48px] text-center font-mono text-[16px] font-semibold tabular-nums">
                    {interval}
                  </span>
                  <Button
                    variant="secondary"
                    size="icon"
                    className="w-[44px] h-[44px]"
                    aria-label="+"
                    onClick={() => setInterval((prev) => prev + 1)}
                  >
                    <Plus className="w-4 h-4" aria-hidden="true" />
                  </Button>
                </div>
              </div>

              {recurrenceType === "weekly" ? (
                <div className="flex flex-col gap-2">
                  <span className="text-[14px] font-medium text-on-surface-variant">
                    {tRecurrence("weekdaysLabel")}
                  </span>
                  <div className="flex flex-wrap gap-2">
                    {WEEKDAYS.map((day) => (
                      <FilterChip
                        key={day}
                        selected={weekdays.includes(day)}
                        onClick={() => toggleWeekday(day)}
                        className="min-w-[48px] px-3"
                      >
                        {tRecurrence(`weekdays.${String(day)}` as `weekdays.${"0" | "1" | "2" | "3" | "4" | "5" | "6"}`)}
                      </FilterChip>
                    ))}
                  </div>
                </div>
              ) : null}

              {recurrenceType === "monthly" ? (
                <label className="flex flex-col gap-1.5">
                  <span className="text-[14px] font-medium text-on-surface-variant">
                    {tRecurrence("dayOfMonthLabel")}
                  </span>
                  <input
                    type="number"
                    min={1}
                    max={31}
                    value={dayOfMonth}
                    onChange={(event) => setDayOfMonth(event.target.value)}
                    className="w-32 min-h-[44px] px-3 rounded-[12px] bg-surface-container-low text-on-surface border border-outline-variant font-mono text-[14px]"
                  />
                </label>
              ) : null}

              <div className="flex flex-col gap-2">
                <span className="text-[14px] font-medium text-on-surface-variant">
                  {tRecurrence("anchorLabel")}
                </span>
                <div className="flex flex-wrap gap-2">
                  <FilterChip
                    selected={anchor === "due_at"}
                    onClick={() => setAnchor("due_at")}
                  >
                    {tRecurrence("anchorDueAt")}
                  </FilterChip>
                  <FilterChip
                    selected={anchor === "completed_at"}
                    onClick={() => setAnchor("completed_at")}
                  >
                    {tRecurrence("anchorCompletedAt")}
                  </FilterChip>
                </div>
              </div>
            </div>
          ) : null}
        </fieldset>
      </form>
    </Modal>
  );
}
