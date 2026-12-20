import createClient from "openapi-fetch";
import { headers } from "next/headers";

import { getServerRuntimeEnv, type ServerRuntimeEnv } from "@/shared/config/env";
import type { paths } from "@/shared/api/generated/schema";
import { DEFAULT_API_TIMEOUT_MS, type AlfheimApiClient } from "./client";

/**
 * Extract only Variant A reverse-proxy auth headers from an incoming request header map.
 */
export function extractForwardedAuthHeaders(
  incomingHeaders: Headers,
  env: Pick<ServerRuntimeEnv, "authUserHeader" | "authFallbackUserHeader"> = getServerRuntimeEnv(),
): Record<string, string> {
  const forwarded: Record<string, string> = {};
  for (const headerName of [env.authUserHeader, env.authFallbackUserHeader]) {
    const value = incomingHeaders.get(headerName)?.trim();
    if (value) {
      forwarded[headerName] = value;
    }
  }
  return forwarded;
}

/**
 * Rewrite OpenAPI-generated "/api/..." paths when API_BASE_PATH is customized in .env.
 */
export function rewriteUpstreamApiUrl(
  rawUrl: string,
  env: Pick<ServerRuntimeEnv, "internalApiUrl" | "apiBasePath">,
): string {
  const parsed = new URL(rawUrl);
  const apiPrefix = "/api";
  if (
    env.apiBasePath !== apiPrefix &&
    (parsed.pathname === apiPrefix || parsed.pathname.startsWith(`${apiPrefix}/`))
  ) {
    parsed.pathname = `${env.apiBasePath}${parsed.pathname.slice(apiPrefix.length)}`;
  }
  return parsed.toString();
}

/**
 * Create a server-side API client talking directly to INTERNAL_API_URL over alfheim_task_net.
 */
export async function createServerApiClient(options?: {
  timeoutMs?: number;
}): Promise<AlfheimApiClient> {
  const env = getServerRuntimeEnv();
  const incomingHeaders = await headers();
  const authHeaders = extractForwardedAuthHeaders(incomingHeaders, env);
  const timeoutMs = options?.timeoutMs ?? DEFAULT_API_TIMEOUT_MS;

  const customFetch: typeof fetch = async (input, init) => {
    const rawUrl =
      typeof input === "string"
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    const rewrittenUrl = rewriteUpstreamApiUrl(rawUrl, env);

    const requestHeaders = new Headers(
      input instanceof Request ? input.headers : init?.headers,
    );
    for (const [key, value] of Object.entries(authHeaders)) {
      if (!requestHeaders.has(key)) {
        requestHeaders.set(key, value);
      }
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const requestInit: RequestInit =
        input instanceof Request
          ? {
              method: init?.method ?? input.method,
              headers: requestHeaders,
              body: init?.body ?? (input.method !== "GET" && input.method !== "HEAD" ? input.body : undefined),
              cache: "no-store",
              signal: controller.signal,
            }
          : {
              ...init,
              headers: requestHeaders,
              cache: "no-store",
              signal: controller.signal,
            };
      return await fetch(rewrittenUrl, requestInit);
    } finally {
      clearTimeout(timer);
    }
  };

  return createClient<paths>({
    baseUrl: env.internalApiUrl,
    fetch: customFetch,
  });
}
