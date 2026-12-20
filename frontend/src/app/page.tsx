import { headers } from "next/headers";

import { listChores, type Chore } from "@/features/chores/api/choresAdapter";
import {
  ChoreBoardView,
  type SerializedLoadError,
} from "@/features/chores/components/ChoreBoardView";
import { ApiClientError } from "@/shared/api/errors";
import { createServerApiClient, extractForwardedAuthHeaders } from "@/shared/api/serverClient";
import { getServerRuntimeEnv } from "@/shared/config/env";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const env = getServerRuntimeEnv();
  const incomingHeaders = await headers();
  const authHeaders = extractForwardedAuthHeaders(incomingHeaders, env);
  const initialUser =
    authHeaders[env.authUserHeader] ?? authHeaders[env.authFallbackUserHeader] ?? null;

  let initialChores: Chore[] = [];
  let initialError: SerializedLoadError | null = null;

  try {
    const client = await createServerApiClient();
    const result = await listChores(client, { limit: 100 });
    initialChores = result.items;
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
    <ChoreBoardView
      initialChores={initialChores}
      initialError={initialError}
      initialUser={initialUser}
    />
  );
}
