import { describe, expect, it } from "vitest";

import {
  buildPublicEndpointUrl,
  normalizeBasePath,
  resolveAllowedUpstreamPath,
  withBasePath,
} from "@/shared/config/routing";

describe("reverse-proxy basePath routing", () => {
  it("normalizes empty, root, and subpath values cleanly", () => {
    expect(normalizeBasePath("")).toBe("");
    expect(normalizeBasePath("   ")).toBe("");
    expect(normalizeBasePath("/")).toBe("");
    expect(normalizeBasePath("tasks")).toBe("/tasks");
    expect(normalizeBasePath("/tasks/")).toBe("/tasks");
    expect(normalizeBasePath("/home/tasks///")).toBe("/home/tasks");
  });

  it("prefixes paths with basePath without duplicating an existing prefix", () => {
    expect(withBasePath("/api/backend/api/chores", "")).toBe("/api/backend/api/chores");
    expect(withBasePath("/api/backend/api/chores", "/tasks")).toBe(
      "/tasks/api/backend/api/chores",
    );
    expect(withBasePath("/tasks/api/status", "/tasks")).toBe("/tasks/api/status");
    expect(withBasePath("/", "/tasks")).toBe("/tasks");
  });

  it("builds public MCP endpoint URLs honoring baseUrl and basePath", () => {
    expect(buildPublicEndpointUrl("/mcp", "https://tasks.local", "")).toBe(
      "https://tasks.local/mcp",
    );
    expect(buildPublicEndpointUrl("/mcp", "https://home.local/", "/tasks")).toBe(
      "https://home.local/tasks/mcp",
    );
  });
});

describe("BFF proxy upstream path allowlist", () => {
  it("allows chores, home-assistant rules/events, and system probes", () => {
    expect(resolveAllowedUpstreamPath(["api", "chores"], "/api")).toBe("/api/chores");
    expect(resolveAllowedUpstreamPath(["api", "chores", "123", "complete"], "/v1")).toBe(
      "/v1/chores/123/complete",
    );
    expect(resolveAllowedUpstreamPath(["api", "home-assistant", "rules"], "/api")).toBe(
      "/api/home-assistant/rules",
    );
    expect(resolveAllowedUpstreamPath(["api", "home-assistant", "events"], "/api")).toBe(
      "/api/home-assistant/events",
    );
    expect(resolveAllowedUpstreamPath(["api", "home-assistant", "settings"], "/api")).toBe(
      "/api/home-assistant/settings",
    );
    expect(resolveAllowedUpstreamPath(["health"], "/api")).toBe("/health");
    expect(resolveAllowedUpstreamPath(["ready"], "/api")).toBe("/ready");
  });

  it("blocks inbound webhook triggers, traversal segments, and unknown paths", () => {
    expect(
      resolveAllowedUpstreamPath(["api", "home-assistant", "webhooks", "trigger"], "/api"),
    ).toBeNull();
    expect(resolveAllowedUpstreamPath(["api", "chores", "..", "mcp"], "/api")).toBeNull();
    expect(resolveAllowedUpstreamPath(["mcp"], "/api")).toBeNull();
    expect(resolveAllowedUpstreamPath([], "/api")).toBeNull();
  });
});
