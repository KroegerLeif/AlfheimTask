import { unwrapApiResponse, type AlfheimApiClient } from "@/shared/api/client";
import type { components } from "@/shared/api/generated/schema";

export type AutomationRule = components["schemas"]["AutomationRuleResponse"];
export type AutomationRuleList = components["schemas"]["AutomationRuleListResponse"];
export type AutomationRuleCreate = components["schemas"]["AutomationRuleCreateRequest"];
export type AutomationRuleUpdate = components["schemas"]["AutomationRuleUpdateRequest"];
export type AutomationRuleTestRequest = components["schemas"]["AutomationRuleTestRequest"];
export type AutomationRuleTestResult = components["schemas"]["AutomationRuleTestResponse"];
export type WebhookEvent = components["schemas"]["WebhookEventResponse"];
export type WebhookEventList = components["schemas"]["WebhookEventListResponse"];
export type HomeAssistantSettings = components["schemas"]["HomeAssistantSettingsResponse"];
export type HomeAssistantSettingsUpdate =
  components["schemas"]["HomeAssistantSettingsUpdateRequest"];
export type TriggerAction = components["schemas"]["TriggerAction"];
export type CallbackType = components["schemas"]["CallbackType"];
export type ChorePriority = components["schemas"]["ChorePriority"];
export type OutboundCallbackInput = components["schemas"]["OutboundCallbackInput"];

export async function listAutomationRules(
  client: AlfheimApiClient,
  limit = 100,
): Promise<AutomationRuleList> {
  return unwrapApiResponse(
    client.GET("/api/home-assistant/rules", {
      params: { query: { limit, offset: 0 } },
    }),
  );
}

export async function createAutomationRule(
  client: AlfheimApiClient,
  body: AutomationRuleCreate,
): Promise<AutomationRule> {
  return unwrapApiResponse(
    client.POST("/api/home-assistant/rules", {
      body,
    }),
  );
}

export async function updateAutomationRule(
  client: AlfheimApiClient,
  ruleId: string,
  body: AutomationRuleUpdate,
): Promise<AutomationRule> {
  return unwrapApiResponse(
    client.PATCH("/api/home-assistant/rules/{rule_id}", {
      params: { path: { rule_id: ruleId } },
      body,
    }),
  );
}

export async function deleteAutomationRule(
  client: AlfheimApiClient,
  ruleId: string,
): Promise<void> {
  await unwrapApiResponse(
    client.DELETE("/api/home-assistant/rules/{rule_id}", {
      params: { path: { rule_id: ruleId } },
    }),
  );
}

export async function testAutomationRule(
  client: AlfheimApiClient,
  ruleId: string,
  body: AutomationRuleTestRequest = {
    dry_run: true,
    invoke_callback: false,
    update_if_open: false,
  },
): Promise<AutomationRuleTestResult> {
  return unwrapApiResponse(
    client.POST("/api/home-assistant/rules/{rule_id}/test", {
      params: { path: { rule_id: ruleId } },
      body,
    }),
  );
}

export async function listWebhookEvents(
  client: AlfheimApiClient,
  limit = 25,
): Promise<WebhookEventList> {
  return unwrapApiResponse(
    client.GET("/api/home-assistant/events", {
      params: { query: { limit, offset: 0 } },
    }),
  );
}

export async function getHomeAssistantSettings(
  client: AlfheimApiClient,
): Promise<HomeAssistantSettings> {
  return unwrapApiResponse(client.GET("/api/home-assistant/settings"));
}

export async function updateHomeAssistantSettings(
  client: AlfheimApiClient,
  body: HomeAssistantSettingsUpdate,
): Promise<HomeAssistantSettings> {
  return unwrapApiResponse(
    client.PATCH("/api/home-assistant/settings", {
      body,
    }),
  );
}
