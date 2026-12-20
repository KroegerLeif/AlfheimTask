# Tutorial: First Proxmox Deployment

This tutorial walks through deploying AlfheimTask for the first time on a Proxmox Debian/Ubuntu VM running Docker Engine and the Docker Compose plugin.

> **Security Scope:** AlfheimTask is designed for **LAN / Tailscale / VPN access only** behind a local HTTPS reverse proxy. The default [`compose.yaml`](../../../compose.yaml) exposes **zero host ports**.

## Prerequisites

- A Proxmox VM (or LXC with Docker support) running Docker Engine and `docker compose` v2.24+.
- Access to the private GHCR container images (`ghcr.io/kroegerleif/alfheim-task-backend` and `ghcr.io/kroegerleif/alfheim-task-frontend`), or a local checkout to build images on the host.
- A local HTTPS reverse proxy (such as Caddy, Nginx, or Traefik) that terminates TLS and injects an authenticated user header (`X-Forwarded-User` or `X-Auth-Request-User`).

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
