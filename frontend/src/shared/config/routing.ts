/**
 * Normalize a configured basePath to either "" (root) or "/segment" without trailing slash.
 */
export function normalizeBasePath(rawValue: string | undefined | null): string {
  const trimmed = (rawValue ?? "").trim();
  if (!trimmed || trimmed === "/") {
    return "";
  }
  const withLeadingSlash = trimmed.startsWith("/") ? trimmed : `/${trimmed}`;
  return withLeadingSlash.replace(/\/+$/, "");
}

/**
 * Prefix an application-relative path with the configured reverse-proxy basePath.
 */
export function withBasePath(path: string, basePath: string = getPublicBasePath()): string {
  const normalizedBase = normalizeBasePath(basePath);
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  if (!normalizedBase) {
    return normalizedPath;
  }
  if (normalizedPath === normalizedBase || normalizedPath.startsWith(`${normalizedBase}/`)) {
    return normalizedPath;
  }
  return normalizedPath === "/" ? normalizedBase : `${normalizedBase}${normalizedPath}`;
}

export function getPublicBasePath(): string {
  return normalizeBasePath(process.env.NEXT_PUBLIC_BASE_PATH);
}

/**
 * Build an absolute URL from NEXT_PUBLIC_BASE_URL + optional basePath for display (e.g. MCP info).
 */
export function buildPublicEndpointUrl(
  path: string,
  baseUrl: string = process.env.NEXT_PUBLIC_BASE_URL ?? "",
  basePath: string = getPublicBasePath(),
): string {
  const trimmedUrl = baseUrl.trim().replace(/\/+$/, "");
  const fullPath = withBasePath(path, basePath);
  if (!trimmedUrl) {
    return fullPath;
  }
  return `${trimmedUrl}${fullPath}`;
}

/**
 * Allowlist browser proxy paths to authenticated UI REST slices and health probes.
 * Inbound HA webhook endpoints require server-to-server webhook secrets and stay blocked here.
 */
export function resolveAllowedUpstreamPath(
  segments: string[],
  apiBasePath: string,
): string | null {
  if (segments.length === 0) {
    return null;
  }

  for (const segment of segments) {
    if (!segment || segment === "." || segment === ".." || segment.includes("\\")) {
      return null;
    }
  }

  if (segments.length === 1 && (segments[0] === "health" || segments[0] === "ready")) {
    return `/${segments[0]}`;
  }

  if (segments[0] !== "api") {
    return null;
  }

  const subPath = segments.slice(1);
  const isChoresPath = subPath[0] === "chores";
  const isHomeAssistantUiPath =
    subPath[0] === "home-assistant" &&
    (subPath[1] === "rules" || subPath[1] === "events" || subPath[1] === "settings");

  if (!isChoresPath && !isHomeAssistantUiPath) {
    return null;
  }

  return `${apiBasePath}/${subPath.join("/")}`;
}
