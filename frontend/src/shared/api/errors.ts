export type ApiErrorKind =
  | "auth"
  | "database_unavailable"
  | "network"
  | "timeout"
  | "validation"
  | "not_found"
  | "conflict"
  | "server";

export interface SerializedLoadError {
  kind: ApiErrorKind;
  message: string;
  code: string;
}

export interface BackendErrorEnvelope {
  error?: {
    code?: string;
    message?: string;
    trace_id?: string;
  };
  detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>;
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly kind: ApiErrorKind;
  readonly traceId?: string;

  constructor(options: {
    message: string;
    status: number;
    code: string;
    kind: ApiErrorKind;
    traceId?: string;
  }) {
    super(options.message);
    this.name = "ApiClientError";
    this.status = options.status;
    this.code = options.code;
    this.kind = options.kind;
    this.traceId = options.traceId;
  }

  get isAuthError(): boolean {
    return this.kind === "auth";
  }

  get isConnectivityError(): boolean {
    return (
      this.kind === "network" ||
      this.kind === "timeout" ||
      this.kind === "database_unavailable"
    );
  }
}

export function classifyApiError(status: number, body: unknown): ApiClientError {
  const envelope =
    body && typeof body === "object" ? (body as BackendErrorEnvelope) : undefined;
  const backendError = envelope?.error;
  const code = backendError?.code ?? `http_${status}`;
  const traceId = backendError?.trace_id;

  let message = backendError?.message ?? "";
  if (!message && typeof envelope?.detail === "string") {
    message = envelope.detail;
  } else if (!message && Array.isArray(envelope?.detail)) {
    message = envelope.detail
      .map((entry) => entry.msg)
      .filter((msg): msg is string => Boolean(msg))
      .join("; ");
  }
  if (!message) {
    message = `Request failed with HTTP ${status}`;
  }

  let kind: ApiErrorKind = "server";
  if (status === 401 || status === 403 || code === "authentication_required") {
    kind = "auth";
  } else if (status === 503 && code === "database_unavailable") {
    kind = "database_unavailable";
  } else if (status === 502 || status === 503 || status === 504) {
    kind = "network";
  } else if (status === 400 || status === 422) {
    kind = "validation";
  } else if (status === 404) {
    kind = "not_found";
  } else if (status === 409) {
    kind = "conflict";
  }

  return new ApiClientError({
    message,
    status,
    code,
    kind,
    traceId,
  });
}

export function toConnectivityError(err: unknown): ApiClientError {
  if (err instanceof ApiClientError) {
    return err;
  }
  if (err instanceof DOMException && err.name === "TimeoutError") {
    return new ApiClientError({
      message: "Backend request timed out",
      status: 504,
      code: "request_timeout",
      kind: "timeout",
    });
  }
  if (err instanceof Error && err.name === "AbortError") {
    return new ApiClientError({
      message: "Backend request timed out",
      status: 504,
      code: "request_timeout",
      kind: "timeout",
    });
  }
  return new ApiClientError({
    message: err instanceof Error ? err.message : "Backend unreachable",
    status: 0,
    code: "network_error",
    kind: "network",
  });
}
