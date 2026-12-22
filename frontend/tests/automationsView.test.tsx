import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { NextIntlClientProvider } from "next-intl";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as homeAssistantAdapter from "@/features/home-assistant/api/homeAssistantAdapter";
import type {
  AutomationRule,
  HomeAssistantSettings,
} from "@/features/home-assistant/api/homeAssistantAdapter";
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

const SAMPLE_SETTINGS: HomeAssistantSettings = {
  base_url: "http://homeassistant.local:8123",
  base_url_source: "env",
  callback_enabled: false,
  callback_enabled_source: "env",
  api_token_configured: false,
  api_token_source: "none",
  webhook_secret_configured: false,
  webhook_secret_source: "none",
  encryption_available: true,
  webhook_endpoint_path: "/api/home-assistant/webhooks/trigger",
  updated_by: null,
  updated_at: null,
};

describe("AutomationsView", () => {
  afterEach(() => {
    cleanup();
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

  it("saves write-only Home Assistant settings and clears secret inputs after save", async () => {
    const updatedSettings: HomeAssistantSettings = {
      ...SAMPLE_SETTINGS,
      base_url: "http://192.168.10.42:8123",
      base_url_source: "database",
      callback_enabled: true,
      callback_enabled_source: "database",
      api_token_configured: true,
      api_token_source: "database",
      webhook_secret_configured: true,
      webhook_secret_source: "database",
      updated_by: "dev-user",
      updated_at: "2026-12-22T12:00:00Z",
    };
    const patchSpy = vi
      .spyOn(homeAssistantAdapter, "updateHomeAssistantSettings")
      .mockResolvedValue(updatedSettings);

    render(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <AutomationsView
          initialRules={[]}
          initialEvents={[]}
          initialSettings={SAMPLE_SETTINGS}
          mcpEndpointUrl="https://tasks.local/mcp"
          webhookEndpointUrl="https://tasks.local/api/home-assistant/webhooks/trigger"
        />
      </NextIntlClientProvider>,
    );

    const baseUrlInput = screen.getByLabelText("Home Assistant Base URL (HA_BASE_URL)");
    const callbackCheckbox = screen.getByLabelText("Enable outbound completion callbacks");
    const apiTokenInput = screen.getByLabelText("Long-Lived Access Token (HA_API_TOKEN)");
    const webhookSecretInput = screen.getByLabelText("Inbound Webhook Secret (HA_WEBHOOK_SECRET)");

    fireEvent.change(baseUrlInput, { target: { value: "http://192.168.10.42:8123" } });
    fireEvent.click(callbackCheckbox);
    fireEvent.change(apiTokenInput, { target: { value: "super-secret-ha-token" } });
    fireEvent.change(webhookSecretInput, { target: { value: "very-strong-webhook-secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Save Settings" }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(expect.anything(), {
        base_url: "http://192.168.10.42:8123",
        callback_enabled: true,
        api_token: "super-secret-ha-token",
        webhook_secret: "very-strong-webhook-secret",
      });
      expect((apiTokenInput as HTMLInputElement).value).toBe("");
      expect((webhookSecretInput as HTMLInputElement).value).toBe("");
      expect(
        screen.getByText("Home Assistant settings saved and applied immediately."),
      ).toBeInTheDocument();
    });
  });

  it("disables secret inputs and shows banner when encryption key is unavailable", () => {
    render(
      <NextIntlClientProvider locale="en" messages={enMessages}>
        <AutomationsView
          initialRules={[]}
          initialEvents={[]}
          initialSettings={{ ...SAMPLE_SETTINGS, encryption_available: false }}
          mcpEndpointUrl="https://tasks.local/mcp"
        />
      </NextIntlClientProvider>,
    );

    expect(
      screen.getByText(
        "APP_ENCRYPTION_KEY is not configured on the server. Secret fields stay read-only until configured in .env.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Long-Lived Access Token (HA_API_TOKEN)")).toBeDisabled();
    expect(screen.getByLabelText("Inbound Webhook Secret (HA_WEBHOOK_SECRET)")).toBeDisabled();
  });
});
