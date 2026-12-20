import { describe, expect, it } from "vitest";

import { classifyApiError } from "@/shared/api/errors";
import {
  extractForwardedAuthHeaders,
  rewriteUpstreamApiUrl,
} from "@/shared/api/serverClient";

describe("API error classification", () => {
  it("classifies Variant A 401 auth errors and preserves trace_id", () => {
    const err = classifyApiError(401, {
      error: {
        code: "authentication_required",
        message: "Missing authenticated reverse-proxy user header",
        trace_id: "0123456789abcdef",
      },
    });
    expect(err.kind).toBe("auth");
    expect(err.isAuthError).toBe(true);
    expect(err.traceId).toBe("0123456789abcdef");
  });

  it("classifies 503 database_unavailable and 422 validation errors", () => {
    const dbErr = classifyApiError(503, {
      error: { code: "database_unavailable", message: "PostgreSQL down" },
    });
    expect(dbErr.kind).toBe("database_unavailable");
    expect(dbErr.isConnectivityError).toBe(true);

    const validationErr = classifyApiError(422, {
      detail: [{ msg: "Field required" }],
    });
    expect(validationErr.kind).toBe("validation");
    expect(validationErr.message).toContain("Field required");
  });
});

describe("Variant A header forwarding and upstream API rewriting", () => {
  it("forwards only allowlisted reverse-proxy user headers", () => {
    const incoming = new Headers({
      "X-Forwarded-User": "alice",
      "X-HA-Webhook-Secret": "must-never-forward",
      Authorization: "Bearer must-never-forward",
    });

    const forwarded = extractForwardedAuthHeaders(incoming, {
      authUserHeader: "X-Forwarded-User",
      authFallbackUserHeader: "X-Auth-Request-User",
    });

    expect(forwarded).toEqual({ "X-Forwarded-User": "alice" });
  });

  it("rewrites /api prefix when API_BASE_PATH is customized", () => {
    expect(
      rewriteUpstreamApiUrl("http://backend:8000/api/chores?limit=50", {
        internalApiUrl: "http://backend:8000",
        apiBasePath: "/v2",
      }),
    ).toBe("http://backend:8000/v2/chores?limit=50");
  });
});
