# Tutorial: First Proxmox Deployment

This tutorial walks through deploying AlfheimTask for the first time on a Proxmox Debian/Ubuntu VM running Docker Engine and the Docker Compose plugin.

> **Security Scope:** AlfheimTask is designed for **LAN / Tailscale / VPN access only** behind a local HTTPS reverse proxy. The default [`compose.yaml`](../../../compose.yaml) exposes **zero host ports**.

## Prerequisites

- A Proxmox VM (or LXC with Docker support) running Docker Engine and `docker compose` v2.24+.
- Access to the private GHCR container images (`ghcr.io/kroegerleif/alfheim-task-backend` and `ghcr.io/kroegerleif/alfheim-task-frontend`), or a local checkout to build images on the host.
- A local HTTPS reverse proxy (such as Caddy, Nginx, or Traefik) that terminates TLS and injects an authenticated user header (`X-Forwarded-User` or `X-Auth-Request-User`).

## Required Inputs to Start

Before running `docker compose up -d`, supply the required values in `.env`. Prebuilt GHCR images can be pulled directly once `main` is released (or built locally via `docker compose build` before the first release).

| Variable | Required? | Default / Example | Notes |
| --- | --- | --- | --- |
| `APP_ENV` | Required | `production` | Enables strict auth-bypass and secret validation. |
| `POSTGRES_PASSWORD` | Required | *(generate strong secret)* | Used by the bundled `postgres:17-alpine` service. |
| `DATABASE_URL` | Required | `postgresql+psycopg://alfheim_task:<password>@postgres:5432/alfheim_task` | Must match `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB`. |
| `HA_WEBHOOK_SECRET` | Required | *(generate strong secret)* | Backend refuses startup in `production` if blank or `change-me`. |
| `HOUSEHOLD_SLUG` | Required | `dobby` | Lowercase identifier scoping your household's data. |
| `NEXT_PUBLIC_BASE_URL` | Required | `https://tasks.local` | External LAN/VPN HTTPS origin of your reverse proxy. |
| `TZ` | Optional | `Europe/Berlin` | Validated via `ZoneInfo`; controls recurrence scheduling. |
| `BACKEND_IMAGE` / `FRONTEND_IMAGE` | Optional | `ghcr.io/kroegerleif/alfheim-task-*:latest` | Pullable from GHCR once released on `main`; pin a release tag (e.g. `:v1.0.0`) in production. |
| `NEXT_PUBLIC_BASE_PATH` | Optional | *(empty)* | Leave empty for subdomain deployments; set (e.g. `/tasks`) and run `docker compose build frontend` for subpath hosting. |
| `NEXT_PUBLIC_DEFAULT_LOCALE` | Optional | `de` | UI chrome language (`de` or `en`); never translates chores. |
| `OTEL_ENABLED` / `OTEL_EXPORTER_OTLP_ENDPOINT` | Optional | `true` / `http://otel-collector:4318` | Set `OTEL_ENABLED=false` if no OTLP collector is running yet. |
| `HA_CALLBACK_ENABLED` / `HA_API_TOKEN` | Optional | `false` / *(unused while false)* | Set a real Home Assistant token only when enabling outbound callbacks. |

## Automated Installation on Proxmox VE (Recommended)

Run [`scripts/proxmox-install.sh`](../../../scripts/proxmox-install.sh) directly on your Proxmox VE host (as `root`) to provision an unprivileged Debian 12 LXC (`nesting=1,keyctl=1`), install Docker Engine + Compose v2, generate and validate a `0600` `.env` file, start `compose.yaml` on `alfheim_task_net` with zero exposed host ports, and verify `/health`, `/ready`, and `/api/status` automatically.

### Option A: Automatic DHCP (Default)

```sh
curl -fsSL https://raw.githubusercontent.com/KroegerLeif/AlfheimTask/main/scripts/proxmox-install.sh | bash
```

If `--ip-mode` and `--ip` are omitted, the installer defaults to `ip=dhcp` and reports the assigned LAN IPv4 address once the container boots.

### Option B: Explicit Static IPv4 (CIDR + Gateway)

```sh
curl -fsSL https://raw.githubusercontent.com/KroegerLeif/AlfheimTask/main/scripts/proxmox-install.sh | bash -s -- \
  --ip-mode static \
  --ip 192.168.10.50/24 \
  --gateway 192.168.10.1 \
  --dns 192.168.10.1
```

Key flags:
- `--ctid`, `--hostname`, `--cores`, `--memory`, `--disk`, `--storage`, `--bridge`, `--vlan`: override LXC sizing and placement.
- `--ref <branch-or-tag>` (default `main`) and `--image-tag <tag>` (default `latest`): pin a specific release tag (e.g. `v1.0.0`).
- `--build-local`: clone the repository inside the LXC and run `docker compose build` instead of pulling GHCR images (useful for pre-release testing on `dev` or custom `NEXT_PUBLIC_BASE_PATH` subpaths).
- `--ghcr-user <user>` and `--ghcr-token-env <VAR>`: optional fallback if pulling private GHCR packages (default pulls public GHCR images unauthenticated).
- `--dry-run`: validate IP and `.env` inputs and print the exact `pct create` and post-install verification plan without touching Proxmox.

After the script confirms `/health`, `/ready`, and `/api/status` inside `alfheim_task_net`, jump straight to [Step 6: Connect Your Local HTTPS Reverse Proxy](#step-6-connect-your-local-https-reverse-proxy).

---

## Manual Deployment Steps

If you already manage a Proxmox VM/LXC with Docker installed, follow the manual steps below.

## Step 1: Prepare the Deployment Directory

On your Proxmox Docker host, clone the repository (or copy `compose.yaml` and `.env.example` into `/opt/alfheim-task`):

```sh
git clone https://github.com/KroegerLeif/AlfheimTask.git /opt/alfheim-task
cd /opt/alfheim-task
cp .env.example .env
chmod 600 .env
```

## Step 2: Configure `.env` for Production

Edit `.env` and replace every placeholder value. At a minimum, verify these settings:

```dotenv
APP_ENV=production
TZ=Europe/Berlin

# Pin a concrete release tag from CHANGELOG.md when available.
BACKEND_IMAGE=ghcr.io/kroegerleif/alfheim-task-backend:latest
FRONTEND_IMAGE=ghcr.io/kroegerleif/alfheim-task-frontend:latest

HOUSEHOLD_SLUG=dobby
AUTH_USER_HEADER=X-Forwarded-User
AUTH_FALLBACK_USER_HEADER=X-Auth-Request-User
DEV_AUTH_BYPASS=false

POSTGRES_DB=alfheim_task
POSTGRES_USER=alfheim_task
POSTGRES_PASSWORD=<generate-strong-password>
DATABASE_URL=postgresql+psycopg://alfheim_task:<generate-strong-password>@postgres:5432/alfheim_task

NEXT_PUBLIC_BASE_URL=https://tasks.local
NEXT_PUBLIC_BASE_PATH=
INTERNAL_API_URL=http://backend:8000
NEXT_PUBLIC_DEFAULT_LOCALE=de

# Required non-placeholder secret when APP_ENV=production.
HA_WEBHOOK_SECRET=<generate-strong-secret>
```

> **Production Guardrails:** When `APP_ENV=production`, the backend refuses to start if `DEV_AUTH_BYPASS=true`, if `HA_WEBHOOK_SECRET` is blank or `change-me`, or if `HA_CALLBACK_ENABLED=true` while `HA_API_TOKEN` is blank or `change-me`.

See the [Environment Variables Reference](../reference/environment-variables.md) for all keys.

## Step 3: Authenticate with GHCR (or Build Locally)

If pulling private prebuilt images from GitHub Container Registry:

```sh
echo "<github-pat-with-read-packages>" | docker login ghcr.io -u <github-username> --password-stdin
docker compose pull
```

If you prefer building locally (for example, to customize `NEXT_PUBLIC_BASE_PATH` for a subpath deployment):

```sh
docker compose build
```

## Step 4: Validate and Start the Stack

Validate the resolved Compose configuration first:

```sh
docker compose config --quiet
```

Start the stack:

```sh
docker compose up -d
```

Startup sequence on `alfheim_task_net`:

1. `postgres` boots and passes its `pg_isready` health check.
2. `backend-migrate` runs `alembic upgrade head` once and exits `0`.
3. `backend` starts FastAPI + mounted FastMCP after `backend-migrate` completes successfully.
4. `frontend` starts Next.js standalone after `backend` reports healthy.

## Step 5: Verify Internal Health Without Exposing Ports

Check container statuses:

```sh
docker compose ps
```

Verify liveness and PostgreSQL readiness directly inside `alfheim_task_net`:

```sh
docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/ready').read().decode())"
docker compose exec frontend node -e "fetch('http://127.0.0.1:3000/api/status').then(r=>r.text()).then(console.log)"
```

Expected results:
- `/health` returns `{"status":"ok",...}`
- `/ready` returns `{"status":"ready","database":"ok"}`
- `/api/status` returns `{"state":"online","backendReachable":true,"databaseReady":true,...}`

## Step 6: Connect Your Local HTTPS Reverse Proxy

Attach your local HTTPS reverse proxy to `alfheim_task_net` and route traffic to `frontend:3000` (and `backend:8000` for `/mcp` and Home Assistant webhooks). Continue with [Configure the Local HTTPS Reverse Proxy](../how-to/reverse-proxy.md).
