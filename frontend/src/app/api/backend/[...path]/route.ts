import { NextRequest, NextResponse } from "next/server";

import { getServerRuntimeEnv } from "@/shared/config/env";
import { resolveAllowedUpstreamPath } from "@/shared/config/routing";
import { extractForwardedAuthHeaders } from "@/shared/api/serverClient";

const PROXY_TIMEOUT_MS = 10_000;

async function handleProxy(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
): Promise<NextResponse> {
  const { path } = await context.params;
  const env = getServerRuntimeEnv();
  const upstreamPath = resolveAllowedUpstreamPath(path, env.apiBasePath);

  if (!upstreamPath) {
    return NextResponse.json(
      {
        error: {
          code: "proxy_path_forbidden",
          message: "Requested backend path is not exposed to the browser proxy",
        },
      },
      { status: 404 },
    );
  }

  const upstreamUrl = new URL(`${env.internalApiUrl}${upstreamPath}`);
  request.nextUrl.searchParams.forEach((value, key) => {
    upstreamUrl.searchParams.append(key, value);
  });

  const outboundHeaders = new Headers();
  const forwardedAuth = extractForwardedAuthHeaders(request.headers, env);
  for (const [key, value] of Object.entries(forwardedAuth)) {
    outboundHeaders.set(key, value);
  }

  const accept = request.headers.get("accept");
  if (accept) {
    outboundHeaders.set("accept", accept);
  }
  const contentType = request.headers.get("content-type");
  if (contentType) {
    outboundHeaders.set("content-type", contentType);
  }

  const method = request.method.toUpperCase();
  const hasBody = method !== "GET" && method !== "HEAD";
  const body = hasBody ? await request.arrayBuffer() : undefined;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), PROXY_TIMEOUT_MS);

  try {
    const upstreamResponse = await fetch(upstreamUrl.toString(), {
      method,
      headers: outboundHeaders,
      body: body && body.byteLength > 0 ? body : undefined,
      cache: "no-store",
      signal: controller.signal,
    });

    if (upstreamResponse.status === 204) {
      return new NextResponse(null, { status: 204 });
    }

    const responseBody = await upstreamResponse.arrayBuffer();
    const responseHeaders = new Headers();
    const upstreamContentType = upstreamResponse.headers.get("content-type");
    if (upstreamContentType) {
      responseHeaders.set("content-type", upstreamContentType);
    }
    responseHeaders.set("cache-control", "no-store");

    return new NextResponse(responseBody, {
      status: upstreamResponse.status,
      headers: responseHeaders,
    });
  } catch (err) {
    const isTimeout = err instanceof Error && err.name === "AbortError";
    return NextResponse.json(
      {
        error: {
          code: isTimeout ? "backend_timeout" : "backend_unreachable",
          message: isTimeout
            ? "Backend did not respond in time"
            : "Backend service is currently unreachable",
        },
      },
      { status: isTimeout ? 504 : 502 },
    );
  } finally {
    clearTimeout(timer);
  }
}

export const GET = handleProxy;
export const POST = handleProxy;
export const PATCH = handleProxy;
export const DELETE = handleProxy;
