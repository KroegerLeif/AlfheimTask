import { NextResponse } from "next/server";

import type { SystemStatusSnapshot } from "@/shared/api/status";
import { getServerRuntimeEnv } from "@/shared/config/env";

const PROBE_TIMEOUT_MS = 3_000;

async function probeEndpoint(url: string): Promise<Response | null> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PROBE_TIMEOUT_MS);
  try {
    return await fetch(url, { cache: "no-store", signal: controller.signal });
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

export async function GET(): Promise<NextResponse<SystemStatusSnapshot>> {
  const env = getServerRuntimeEnv();
  const [healthRes, readyRes] = await Promise.all([
    probeEndpoint(`${env.internalApiUrl}/health`),
    probeEndpoint(`${env.internalApiUrl}/ready`),
  ]);

  if (!healthRes || !healthRes.ok) {
    return NextResponse.json(
      {
        state: "offline",
        backendReachable: false,
        databaseReady: false,
        version: null,
      },
      { headers: { "cache-control": "no-store" } },
    );
  }

  let version: string | null = null;
  try {
    const healthJson = (await healthRes.json()) as { version?: string };
    version = typeof healthJson.version === "string" ? healthJson.version : null;
  } catch {
    version = null;
  }

  const databaseReady = Boolean(readyRes && readyRes.ok);
  return NextResponse.json(
    {
      state: databaseReady ? "online" : "degraded",
      backendReachable: true,
      databaseReady,
      version,
    },
    { headers: { "cache-control": "no-store" } },
  );
}
