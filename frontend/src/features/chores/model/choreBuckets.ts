import type { Chore } from "@/features/chores/api/choresAdapter";

export type ChoreDueBucket = "overdue" | "today" | "this_week" | "later";

export interface ChoreBoardBuckets {
  overdue: Chore[];
  today: Chore[];
  thisWeek: Chore[];
  later: Chore[];
  overdueAndToday: Chore[];
  thisWeekAndUpcoming: Chore[];
  completed: Chore[];
}

const MS_PER_DAY = 24 * 60 * 60 * 1000;

function startOfLocalDay(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate());
}

/**
 * Compute whole local calendar day delta between dueAt and now (negative = overdue).
 */
export function getDueDayDelta(dueAt: string | null | undefined, now: Date = new Date()): number | null {
  if (!dueAt) {
    return null;
  }
  const dueDate = new Date(dueAt);
  if (Number.isNaN(dueDate.getTime())) {
    return null;
  }
  const diffMs = startOfLocalDay(dueDate).getTime() - startOfLocalDay(now).getTime();
  return Math.round(diffMs / MS_PER_DAY);
}

export function classifyChoreDueBucket(
  chore: Pick<Chore, "due_at">,
  now: Date = new Date(),
): ChoreDueBucket {
  const delta = getDueDayDelta(chore.due_at, now);
  if (delta === null) {
    return "later";
  }
  if (delta < 0) {
    return "overdue";
  }
  if (delta === 0) {
    return "today";
  }
  if (delta <= 7) {
    return "this_week";
  }
  return "later";
}

export function groupChoresForBoard(
  chores: readonly Chore[],
  now: Date = new Date(),
): ChoreBoardBuckets {
  const overdue: Chore[] = [];
  const today: Chore[] = [];
  const thisWeek: Chore[] = [];
  const later: Chore[] = [];
  const completed: Chore[] = [];

  for (const chore of chores) {
    if (chore.status === "archived") {
      continue;
    }
    if (chore.status === "completed") {
      completed.push(chore);
      continue;
    }

    const bucket = classifyChoreDueBucket(chore, now);
    if (bucket === "overdue") {
      overdue.push(chore);
    } else if (bucket === "today") {
      today.push(chore);
    } else if (bucket === "this_week") {
      thisWeek.push(chore);
    } else {
      later.push(chore);
    }
  }

  return {
    overdue,
    today,
    thisWeek,
    later,
    overdueAndToday: [...overdue, ...today],
    thisWeekAndUpcoming: [...thisWeek, ...later],
    completed,
  };
}

export function extractUniqueAssignees(chores: readonly Chore[]): string[] {
  const seen = new Set<string>();
  for (const chore of chores) {
    const trimmed = chore.assignee?.trim();
    if (trimmed) {
      seen.add(trimmed);
    }
  }
  return Array.from(seen).sort((a, b) => a.localeCompare(b));
}

export interface PersonalChoresPartition {
  assignedToMe: Chore[];
  householdOpen: Chore[];
}

export function partitionPersonalChores(
  chores: readonly Chore[],
  identity: string,
): PersonalChoresPartition {
  const normalizedIdentity = identity.trim().toLowerCase();
  const assignedToMe: Chore[] = [];
  const householdOpen: Chore[] = [];

  for (const chore of chores) {
    if (chore.status !== "open") {
      continue;
    }
    const assignee = chore.assignee?.trim() ?? "";
    if (!assignee) {
      householdOpen.push(chore);
    } else if (normalizedIdentity && assignee.toLowerCase() === normalizedIdentity) {
      assignedToMe.push(chore);
    }
  }

  return { assignedToMe, householdOpen };
}
