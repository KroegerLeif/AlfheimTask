# How-To: Configure the Local HTTPS Reverse Proxy

AlfheimTask never publishes host ports directly. All browser, wall-tablet, MCP, and Home Assistant traffic reaches `frontend:3000` and `backend:8000` over `alfheim_task_net` via your local HTTPS reverse proxy.

## Authentication Contract (Variant A)

The backend resolves the caller's identity from a reverse-proxy header paired with `HOUSEHOLD_SLUG`:

1. Primary header: `AUTH_USER_HEADER` (default: `X-Forwarded-User`)
2. Fallback header: `AUTH_FALLBACK_USER_HEADER` (default: `X-Auth-Request-User`)

> **Critical Security Rule:** Your reverse proxy **must strip** any client-supplied `X-Forwarded-User` and `X-Auth-Request-User` headers on ingress before injecting the authenticated user identity. Never trust headers coming from browsers or LAN clients directly.

## Routing Split

Every deployment routes three path classes:

| Path (Root Deployment) | Upstream | Auth Mechanism | Notes |
| --- | --- | --- | --- |
| `/` and `/api/backend/*`, `/api/status`, `/_next/*` | `http://frontend:3000` | Proxy user header (`X-Forwarded-User`) | Frontend BFF proxies allowlisted UI calls to `INTERNAL_API_URL` (`http://backend:8000`). |
| `/mcp` and `/mcp/*` | `http://backend:8000` | Proxy user header (`X-Forwarded-User`) | Mounted FastMCP endpoint; disable response buffering for streaming transports. |
| `/api/home-assistant/webhooks/trigger` | `http://backend:8000` | Shared secret header (`X-HA-Webhook-Secret` or `Authorization: Bearer`) | Restrict by source IP/subnet to your Home Assistant host; bypass human SSO prompt. |

## Connecting the Reverse Proxy to `alfheim_task_net`

Because `compose.yaml` exposes no host ports, your reverse proxy container should attach to `alfheim_task_net` as an external Docker network (or attach via a Compose override file). See the ready-to-adapt snippets in [Reverse-Proxy & Compose Snippets](../reference/reverse-proxy-configs.md).

## Subdomain vs. Subpath (`NEXT_PUBLIC_BASE_PATH`) Deployments

### Option 1: Dedicated Subdomain (Default, Prebuilt GHCR Images)

Example URL: `https://tasks.local`

- Keep `NEXT_PUBLIC_BASE_PATH=` empty in `.env`.
- Set `NEXT_PUBLIC_BASE_URL=https://tasks.local`.
- Use prebuilt GHCR images directly without rebuilding.

### Option 2: Subpath Deployment (`NEXT_PUBLIC_BASE_PATH=/tasks`)

Example URL: `https://home.local/tasks`

Next.js bakes `basePath` into client bundles and internal route manifests **during `next build`**. Prebuilt GHCR images use an empty `NEXT_PUBLIC_BASE_PATH`, so subpath deployments require a local frontend build:

1. Configure `.env`:
   ```dotenv
   NEXT_PUBLIC_BASE_URL=https://home.local
   NEXT_PUBLIC_BASE_PATH=/tasks
   ```
2. Rebuild the frontend image with the configured build args:
   ```sh
   docker compose build frontend
   docker compose up -d frontend
   ```
3. Configure your reverse proxy carefully:
   - **Frontend routes (`/tasks` and `/tasks/*`)**: Forward the path **without stripping `/tasks`** to `http://frontend:3000`, because Next.js expects the `/tasks` prefix.
   - **Direct backend routes (`/tasks/mcp/*` and `/tasks/api/home-assistant/webhooks/trigger`)**: **Strip `/tasks`** before forwarding to `http://backend:8000`, because FastAPI mounts `/mcp` and `/api` at its own root (`MCP_MOUNT_PATH` and `API_BASE_PATH`).

## Wall Tablet Session Tip

For wall tablets on your local network, configure your reverse proxy (e.g., Authelia, Authentik, Caddy basic/mTLS, or client-certificate rules) to assign a dedicated household display identity (such as `wall-tablet`) so the tablet stays signed in without interactive logins while still recording who completed each chore.
