import createClient, { type Client } from "openapi-fetch";

import { withBasePath } from "@/shared/config/routing";
import type { paths } from "@/shared/api/generated/schema";
import { ApiClientError, classifyApiError, toConnectivityError } from "./errors";

export type AlfheimApiClient = Client<paths>;

export const DEFAULT_API_TIMEOUT_MS = 8_000;

function createTimeoutFetch(
  baseFetch: typeof fetch = globalThis.fetch,
  timeoutMs: number = DEFAULT_API_TIMEOUT_MS,
): typeof fetch {
  return async (input, init) => {
    const controller = new AbortController();
    const externalSignal = init?.signal;

    const onExternalAbort = () => controller.abort();
    if (externalSignal) {
      if (externalSignal.aborted) {
        controller.abort();
      } else {
        externalSignal.addEventListener("abort", onExternalAbort, { once: true });
      }
    }

    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await baseFetch(input, {
        ...init,
        signal: controller.signal,
      });
    } finally {
      clearTimeout(timer);
      if (externalSignal) {
        externalSignal.removeEventListener("abort", onExternalAbort);
      }
    }
  };
}

/**
 * Create a browser-safe API client targeting the same-origin Next.js BFF proxy.
 * Honors NEXT_PUBLIC_BASE_PATH without exposing INTERNAL_API_URL or secrets to the browser.
 */
export function createBrowserApiClient(options?: {
  basePath?: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
}): AlfheimApiClient {
  const baseUrl = withBasePath("/api/backend", options?.basePath);
  return createClient<paths>({
    baseUrl,
    fetch: createTimeoutFetch(options?.fetchImpl, options?.timeoutMs),
  });
}

/**
 * Unwrap an openapi-fetch result into typed data or throw a structured ApiClientError.
 */
export async function unwrapApiResponse<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result: { data?: T; error?: unknown; response: Response };
  try {
    result = await promise;
  } catch (err) {
    throw toConnectivityError(err);
  }

  if (!result.response.ok) {
    throw classifyApiError(result.response.status, result.error);
  }

  if (result.response.status === 204) {
    return undefined as T;
  }

  if (result.data === undefined) {
    throw new ApiClientError({
      message: "Empty response payload from backend",
      status: result.response.status,
      code: "empty_response",
      kind: "server",
    });
  }

  return result.data;
}
