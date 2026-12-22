# Reference: Environment Variables

All runtime settings are configured via environment variables (see [`.env.example`](../../../.env.example) for the canonical template). Never commit `.env` files or real credentials to Git.

> **Frontend Secret Isolation:** In [`compose.yaml`](../../../compose.yaml), only non-secret routing and Variant A auth-header variables are passed into the `frontend` container. `POSTGRES_PASSWORD`, `DATABASE_URL`, `HA_WEBHOOK_SECRET`, and `HA_API_TOKEN` remain strictly inside backend containers.

## General & Compose

| Variable | Default | Scope | Notes |
| --- | --- | --- | --- |
| `APP_ENV` | `development` | Backend | Allowed values: `development`, `test`, `production`. Production enables strict secret and auth-bypass guardrails. |
| `APP_VERSION` | `0.1.0-dev` | Backend | Reported by `/health` and FastMCP `system_health`. |
| `TZ` | `Europe/Berlin` | All | Validated via Python `ZoneInfo`; drives recurrence calculations and container timezone. |
| `DOCKER_NETWORK` | `alfheim_task_net` | Compose | Name of the internal bridge network. |
| `COMPOSE_PROJECT_NAME` | `alfheim_task` | Compose | Compose project namespace. |
| `BACKEND_IMAGE` | `ghcr.io/kroegerleif/alfheim-task-backend:latest` | Compose | Pin to a tagged release (e.g. `:v1.0.0`) in production. |
| `FRONTEND_IMAGE` | `ghcr.io/kroegerleif/alfheim-task-frontend:latest` | Compose | Pin to a tagged release (e.g. `:v1.0.0`) in production. |

## Household & Authentication (Variant A)

| Variable | Default | Scope | Notes |
| --- | --- | --- | --- |
| `HOUSEHOLD_SLUG` | `dobby` | Backend, Frontend | Lowercase slug (`^[a-z0-9][a-z0-9_-]*$`) scoping all household data. |
| `AUTH_USER_HEADER` | `X-Forwarded-User` | Backend, Frontend | Primary reverse-proxy identity header forwarded by the frontend BFF. |
| `AUTH_FALLBACK_USER_HEADER` | `X-Auth-Request-User` | Backend, Frontend | Fallback identity header if the primary header is absent. |
| `DEV_AUTH_BYPASS` | `false` | Backend | Local dev bypass without a reverse proxy. **Startup fails if `true` when `APP_ENV=production`.** |
| `DEV_AUTH_USER` | `dev-user` | Backend | Fallback user ID used only when `DEV_AUTH_BYPASS=true`. |

## PostgreSQL & Database

| Variable | Default | Scope | Notes |
| --- | --- | --- | --- |
| `POSTGRES_DB` | `alfheim_task` | Postgres | Initial database name for bundled PostgreSQL. |
| `POSTGRES_USER` | `alfheim_task` | Postgres | Database user for bundled PostgreSQL. |
| `POSTGRES_PASSWORD` | `change-me` | Postgres | Must be replaced with a strong password in `.env`. |
| `DATABASE_URL` | `postgresql+psycopg://...@postgres:5432/alfheim_task` | Backend, Migrate | Must use the async `psycopg` v3 scheme (`postgresql+psycopg://`). |

## Backend & Frontend Routing

| Variable | Default | Scope | Notes |
| --- | --- | --- | --- |
| `BACKEND_HOST` | `0.0.0.0` | Backend | Internal bind interface inside the container. |
| `BACKEND_PORT` | `8000` | Backend | Internal listening port inside `alfheim_task_net`. |
| `API_BASE_PATH` | `/api` | Backend, Frontend | Prefix for REST API routers; must differ from `MCP_MOUNT_PATH`. |
| `MCP_MOUNT_PATH` | `/mcp` | Backend, Frontend | Prefix where FastMCP is mounted inside the same FastAPI ASGI service. |
| `INTERNAL_API_URL` | `http://backend:8000` | Frontend | Server-side BFF target URL inside `alfheim_task_net`. |
| `NEXT_PUBLIC_BASE_URL` | `https://tasks.local` | Frontend | External origin shown for copyable endpoint URLs (e.g., MCP). |
| `NEXT_PUBLIC_BASE_PATH` | *(empty)* | Frontend (build + runtime) | Optional subpath prefix (e.g., `/tasks`). Evaluated at `next build` time; requires local image build when non-empty. |
| `NEXT_PUBLIC_DEFAULT_LOCALE` | `de` | Frontend (build + runtime) | Default UI locale (`de` or `en`); never translates user-created chore content. |

## OpenTelemetry (Push-Based OTLP)

| Variable | Default | Scope | Notes |
| --- | --- | --- | --- |
| `OTEL_ENABLED` | `true` | Backend | Master toggle for OpenTelemetry providers. |
| `OTEL_SERVICE_NAME` | `alfheim-task-backend` | Backend | OpenTelemetry `service.name` resource attribute. |
| `OTEL_EXPORTER_OTLP_PROTOCOL` | `http/protobuf` | Backend | Only `http/protobuf` is supported. |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://otel-collector:4318` | Backend | Base OTLP HTTP endpoint (`/v1/traces`, `/v1/metrics`, `/v1/logs` appended automatically). |
| `OTEL_LOGS_EXPORTER` | `otlp` | Backend | One of `otlp`, `console`, `none`. |
| `OTEL_TRACES_EXPORTER` | `otlp` | Backend | One of `otlp`, `console`, `none`. |
| `OTEL_METRICS_EXPORTER` | `otlp` | Backend | One of `otlp`, `console`, `none`. |
| `OTEL_LOG_LEVEL` | `INFO` | Backend | One of `CRITICAL`, `ERROR`, `WARNING`, `INFO`, `DEBUG`. |

## Home Assistant Integration

| Variable | Default | Scope | Notes |
| --- | --- | --- | --- |
| `HA_BASE_URL` | `http://homeassistant.local:8123` | Backend | Local/LAN Home Assistant URL; public hosts are blocked by SSRF guardrails unless allowlisted. |
| `HA_WEBHOOK_HEADER` | `X-HA-Webhook-Secret` | Backend | Header verified in constant time on inbound triggers (`Authorization: Bearer` fallback also accepted). |
| `HA_WEBHOOK_SECRET` | `change-me` | Backend | **Startup fails when `APP_ENV=production` if blank or `change-me`.** |
| `HA_ALLOW_AUTO_CREATE_RULES` | `false` | Backend | Keeps unknown `external_key` webhooks from creating stray chores by default. |
| `HA_CALLBACK_ENABLED` | `false` | Backend | Enables asynchronous outbound completion callbacks to Home Assistant. |
| `HA_API_TOKEN` | `change-me` | Backend | Long-lived HA token. **Startup fails when `APP_ENV=production` and `HA_CALLBACK_ENABLED=true` if blank or `change-me`.** |
| `HA_CALLBACK_TIMEOUT_SECONDS` | `3.0` | Backend | Per-attempt timeout (`0.5`–`15.0` seconds). |
| `HA_CALLBACK_MAX_RETRIES` | `2` | Backend | Retry count on transient callback failures (`0`–`5`). |
| `HA_ALLOWED_HOSTS` | *(empty)* | Backend | Optional comma-separated host allowlist overriding default local/LAN host restrictions. |
