import { normalizeBasePath } from "./routing";

export type SupportedLocale = "de" | "en";

export const SUPPORTED_LOCALES: readonly SupportedLocale[] = ["de", "en"] as const;

export function isSupportedLocale(value: string | undefined | null): value is SupportedLocale {
  return value === "de" || value === "en";
}

export function getDefaultLocale(): SupportedLocale {
  const raw = (process.env.NEXT_PUBLIC_DEFAULT_LOCALE ?? "de").trim().toLowerCase();
  return isSupportedLocale(raw) ? raw : "de";
}

export interface ServerRuntimeEnv {
  internalApiUrl: string;
  apiBasePath: string;
  mcpMountPath: string;
  authUserHeader: string;
  authFallbackUserHeader: string;
  householdSlug: string;
  publicBaseUrl: string;
  publicBasePath: string;
}

/**
 * Read server-only backend routing and Variant A auth settings.
 * Never expose secrets (HA tokens/webhook secrets) through this module.
 */
export function getServerRuntimeEnv(): ServerRuntimeEnv {
  const rawInternalUrl = (process.env.INTERNAL_API_URL ?? "http://127.0.0.1:8000").trim();
  const internalApiUrl = rawInternalUrl.replace(/\/+$/, "");
  const apiBasePath = normalizeBasePath(process.env.API_BASE_PATH ?? "/api") || "/api";
  const mcpMountPath = normalizeBasePath(process.env.MCP_MOUNT_PATH ?? "/mcp") || "/mcp";

  return {
    internalApiUrl,
    apiBasePath,
    mcpMountPath,
    authUserHeader: (process.env.AUTH_USER_HEADER ?? "X-Forwarded-User").trim() || "X-Forwarded-User",
    authFallbackUserHeader:
      (process.env.AUTH_FALLBACK_USER_HEADER ?? "X-Auth-Request-User").trim() ||
      "X-Auth-Request-User",
    householdSlug: (process.env.HOUSEHOLD_SLUG ?? "dobby").trim() || "dobby",
    publicBaseUrl: (process.env.NEXT_PUBLIC_BASE_URL ?? "").trim().replace(/\/+$/, ""),
    publicBasePath: normalizeBasePath(process.env.NEXT_PUBLIC_BASE_PATH),
  };
}
