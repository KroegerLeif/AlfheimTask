import type { SerializedLoadError } from "@/features/chores/components/ChoreBoardView";
import {
  listAutomationRules,
  listWebhookEvents,
  type AutomationRule,
  type WebhookEvent,
} from "@/features/home-assistant/api/homeAssistantAdapter";
import { AutomationsView } from "@/features/home-assistant/components/AutomationsView";
import { ApiClientError } from "@/shared/api/errors";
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

  let initialRules: AutomationRule[] = [];
  let initialEvents: WebhookEvent[] = [];
  let initialError: SerializedLoadError | null = null;

  try {
    const client = await createServerApiClient();
    const [rulesRes, eventsRes] = await Promise.all([
      listAutomationRules(client),
      listWebhookEvents(client),
    ]);
    initialRules = rulesRes.items;
    initialEvents = eventsRes.items;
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
      mcpEndpointUrl={mcpEndpointUrl}
      initialError={initialError}
    />
  );
}
