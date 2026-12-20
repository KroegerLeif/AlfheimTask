import { render, screen } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it } from "vitest";

import type { Chore } from "@/features/chores/api/choresAdapter";
import { ChoreBoardView } from "@/features/chores/components/ChoreBoardView";
import enMessages from "@/messages/en.json";

const SAMPLE_CHORE: Chore = {
  id: "11111111-1111-4111-8111-111111111111",
  household_slug: "dobby",
  title: "Kühlschrank auswischen",
  description: "Nur das Gemüsefach abwischen",
  status: "open",
  priority: "high",
  assignee: "Lena",
  due_at: new Date().toISOString(),
  recurrence: {
    type: "weekly",
    interval: 1,
    weekdays: [0, 3],
    day_of_month: null,
    anchor: "due_at",
  },
  last_completed_at: null,
  last_completed_by: null,
  completion_count: 2,
  created_by: "dev-user",
  created_at: "2026-12-20T08:00:00Z",
  updated_at: "2026-12-20T08:00:00Z",
  archived_at: null,
};

describe("ChoreBoardView", () => {
  it("translates UI chrome to English while keeping user-created content verbatim", () => {
    render(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <ChoreBoardView initialChores={[SAMPLE_CHORE]} />
      </NextIntlClientProvider>,
    );

    // UI chrome is localized to English
    expect(screen.getByRole("heading", { name: "Chore Board" })).toBeInTheDocument();
    expect(screen.getAllByText("Done").length).toBeGreaterThan(0);

    // User-created title, description, and assignee remain strictly untranslated
    expect(screen.getAllByText("Kühlschrank auswischen").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Nur das Gemüsefach abwischen").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Assigned: Lena/).length).toBeGreaterThan(0);
  });

  it("keeps last loaded chores visible when displaying a non-blocking backend error banner", () => {
    render(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <ChoreBoardView
          initialChores={[SAMPLE_CHORE]}
          initialError={{
            kind: "auth",
            code: "authentication_required",
            message: "Missing authenticated reverse-proxy user header",
          }}
        />
      </NextIntlClientProvider>,
    );

    expect(screen.getByText("Reverse-proxy authentication required")).toBeInTheDocument();
    expect(screen.getAllByText("Kühlschrank auswischen").length).toBeGreaterThan(0);
  });
});
