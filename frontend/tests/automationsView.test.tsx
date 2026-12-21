import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as homeAssistantAdapter from "@/features/home-assistant/api/homeAssistantAdapter";
import type { AutomationRule } from "@/features/home-assistant/api/homeAssistantAdapter";
import { AutomationsView } from "@/features/home-assistant/components/AutomationsView";
import enMessages from "@/messages/en.json";

const SAMPLE_RULE: AutomationRule = {
  id: "22222222-2222-4222-8222-222222222222",
  household_slug: "dobby",
  external_key: "vacuum.dustbin_full",
  name: "Vacuum dustbin full",
  enabled: true,
  trigger_action: "ensure_open",
  chore_id: null,
  default_title: "Empty vacuum dustbin",
  default_description: null,
  default_priority: "high",
  default_assignee: "Lena",
  default_due_offset_minutes: 60,
  callback: {
    type: "none",
    webhook_id: null,
    service_domain: null,
    service_name: null,
    payload: null,
  },
  last_triggered_at: null,
  last_callback_at: null,
  last_callback_status: null,
  created_by: "dev-user",
  created_at: "2026-12-20T08:00:00Z",
  updated_at: "2026-12-20T08:00:00Z",
};

describe("AutomationsView", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("requires inline confirmation before deleting an automation rule", async () => {
    const deleteSpy = vi
      .spyOn(homeAssistantAdapter, "deleteAutomationRule")
      .mockResolvedValue(undefined);

    render(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <AutomationsView
          initialRules={[SAMPLE_RULE]}
          initialEvents={[]}
          mcpEndpointUrl="https://tasks.local/mcp"
        />
      </NextIntlClientProvider>,
    );

    // First tap reveals inline confirmation without calling DELETE.
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByText("Delete this automation rule?")).toBeInTheDocument();
    expect(deleteSpy).not.toHaveBeenCalled();

    // Canceling closes the confirmation without deleting.
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByText("Delete this automation rule?")).not.toBeInTheDocument();
    expect(deleteSpy).not.toHaveBeenCalled();

    // Confirming triggers deletion and removes the rule from the list.
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Delete" }));

    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledTimes(1);
      expect(deleteSpy).toHaveBeenCalledWith(expect.anything(), SAMPLE_RULE.id);
      expect(screen.queryByText("Vacuum dustbin full")).not.toBeInTheDocument();
    });
  });
});
