import {
  getHomeAssistantSettings,
  listAutomationRules,
  listWebhookEvents,
  type AutomationRule,
  type HomeAssistantSettings,
  type WebhookEvent,
} from "@/features/home-assistant/api/homeAssistantAdapter";
import { AutomationsView } from "@/features/home-assistant/components/AutomationsView";
import { ApiClientError, type SerializedLoadError } from "@/shared/api/errors";
import { createServerApiClient } from "@/shared/api/serverClient";
import { getServerRuntimeEnv } from "@/shared/config/env";
import { buildPublicEndpointUrl } from "@/shared/config/routing";

export const dynamic = "force-dynamic";

export default async function AutomationsPage() {
  const env = getServerRuntimeEnv();
  const mcpEndpointUrl = buildPublicEndpointUrl(
    env.mcpMountPath,
    env.publicBaseUrl,
    env.publicBasePath,
  );
  let webhookEndpointUrl = buildPublicEndpointUrl(
    `${env.apiBasePath}/home-assistant/webhooks/trigger`,
    env.publicBaseUrl,
    env.publicBasePath,
  );

  let initialRules: AutomationRule[] = [];
  let initialEvents: WebhookEvent[] = [];
  let initialSettings: HomeAssistantSettings | null = null;
  let initialError: SerializedLoadError | null = null;

  try {
    const client = await createServerApiClient();
    const [rulesRes, eventsRes, settingsRes] = await Promise.all([
      listAutomationRules(client),
      listWebhookEvents(client),
      getHomeAssistantSettings(client),
    ]);
    initialRules = rulesRes.items;
    initialEvents = eventsRes.items;
    initialSettings = settingsRes;
    webhookEndpointUrl = buildPublicEndpointUrl(
      settingsRes.webhook_endpoint_path,
      env.publicBaseUrl,
      env.publicBasePath,
    );
  } catch (err) {
    if (err instanceof ApiClientError) {
      initialError = { kind: err.kind, message: err.message, code: err.code };
    } else {
      initialError = {
        kind: "network",
        message: "Backend service is currently unreachable",
        code: "network_error",
      };
    }
  }

  return (
    <AutomationsView
      initialRules={initialRules}
      initialEvents={initialEvents}
      initialSettings={initialSettings}
      mcpEndpointUrl={mcpEndpointUrl}
      webhookEndpointUrl={webhookEndpointUrl}
      initialError={initialError}
    />
  );
}
