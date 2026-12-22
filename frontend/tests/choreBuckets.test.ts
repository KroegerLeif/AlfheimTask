import { describe, expect, it } from "vitest";

import type { Chore } from "@/features/chores/api/choresAdapter";
import {
  classifyChoreDueBucket,
  extractUniqueAssignees,
  groupChoresForBoard,
  partitionPersonalChores,
} from "@/features/chores/model/choreBuckets";

function makeChore(overrides: Partial<Chore>): Chore {
  return {
    id: overrides.id ?? "00000000-0000-0000-0000-000000000001",
    household_slug: "dobby",
    title: "Biomüll rausbringen",
    description: null,
    status: "open",
    priority: "medium",
    assignee: null,
    due_at: null,
    recurrence: {
      type: "none",
      interval: 1,
      weekdays: [],
      day_of_month: null,
      anchor: "due_at",
    },
    last_completed_at: null,
    last_completed_by: null,
    completion_count: 0,
    created_by: "dev-user",
    created_at: "2026-12-20T08:00:00Z",
    updated_at: "2026-12-20T08:00:00Z",
    archived_at: null,
    ...overrides,
  };
}

describe("chore bucket grouping and personal partitioning", () => {
  const now = new Date(2026, 11, 20, 12, 0, 0);

  it("groups overdue, today, this week, later, and completed chores deterministically", () => {
    const overdue = makeChore({
      id: "1",
      due_at: new Date(2026, 11, 18, 10, 0, 0).toISOString(),
    });
    const today = makeChore({
      id: "2",
      due_at: new Date(2026, 11, 20, 18, 0, 0).toISOString(),
    });
    const thisWeek = makeChore({
      id: "3",
      due_at: new Date(2026, 11, 24, 9, 0, 0).toISOString(),
    });
    const later = makeChore({ id: "4", due_at: null });
    const completed = makeChore({ id: "5", status: "completed" });
    const archived = makeChore({ id: "6", status: "archived" });

    expect(classifyChoreDueBucket(overdue, now)).toBe("overdue");
    expect(classifyChoreDueBucket(today, now)).toBe("today");
    expect(classifyChoreDueBucket(thisWeek, now)).toBe("this_week");
    expect(classifyChoreDueBucket(later, now)).toBe("later");

    const grouped = groupChoresForBoard(
      [overdue, today, thisWeek, later, completed, archived],
      now,
    );
    expect(grouped.overdueAndToday.map((c) => c.id)).toEqual(["1", "2"]);
    expect(grouped.thisWeekAndUpcoming.map((c) => c.id)).toEqual(["3", "4"]);
    expect(grouped.completed.map((c) => c.id)).toEqual(["5"]);
  });

  it("extracts unique sorted assignees and partitions personal view", () => {
    const chores = [
      makeChore({ id: "1", assignee: "Lena" }),
      makeChore({ id: "2", assignee: "Max" }),
      makeChore({ id: "3", assignee: null }),
      makeChore({ id: "4", assignee: "Lena", status: "completed" }),
    ];

    expect(extractUniqueAssignees(chores)).toEqual(["Lena", "Max"]);

    const personal = partitionPersonalChores(chores, "lena");
    expect(personal.assignedToMe.map((c) => c.id)).toEqual(["1"]);
    expect(personal.householdOpen.map((c) => c.id)).toEqual(["3"]);
  });
});
