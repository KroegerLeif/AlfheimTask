# Architecture & Feature-Driven Design (FDD)

## Monorepo Boundaries

Maintain exactly five top-level directories:

- `backend/` — Python (`uv`), FastAPI, FastMCP, PostgreSQL, SQLAlchemy 2.x (async), `psycopg` (v3), Alembic, OpenTelemetry.
- `frontend/` — Next.js (App Router), `pnpm`, TypeScript, `next-intl`.
- `scripts/` — Automation, OpenAPI-to-TypeScript generation, version checks, verification helpers.
- `docs/` — Human-only Diátaxis documentation.
- `.ai/` — AI agent governance and templates only.

Do not add an extra top-level `contracts/` directory. Backend Pydantic/FastAPI schemas are the **single source of truth**; scripts generate TypeScript API types/clients into `frontend/src/shared/api/generated/`.

## Backend FDD (`backend/src/alfheim_task/`)

- `core/`: Cross-cutting infrastructure only (settings, async DB engine/session, OpenTelemetry pipeline, auth/household context, Home Assistant client boundary, shared errors/value objects).
- `features/<feature>/`: Vertical slices owning their full stack:
  - `domain/` — Entities, domain rules, value objects (framework-agnostic).
  - `application/` — Use-case services and orchestration.
  - `infrastructure/` — SQLAlchemy async repositories and external adapters.
  - `api/` — FastAPI routers and Pydantic request/response schemas.
  - `mcp/` — FastMCP tool/resource definitions delegating to the **same** `application/` services.
- `entrypoints/`: FastAPI ASGI app factory with **FastMCP mounted inside the same FastAPI ASGI service** (single container, shared DI, shared domain/application services, shared OpenTelemetry pipeline). Never duplicate business logic between REST endpoints and MCP tools.

## Frontend FDD (`frontend/src/`)

- `app/`: Thin Next.js App Router segments delegating to `features/`.
- `features/<feature>/`: Feature-local UI components, hooks, state, and API adapters for **Wall Tablet** and **Mobile** ergonomics.
- `shared/`: Reusable UI primitives/design tokens, layout shells, base-URL-aware API client (`shared/api/generated/`), and i18n utilities.
- `messages/`: UI-only localization catalogs (`en.json`, `de.json`) via `next-intl`. **User-created content (chore titles, notes, household names) is never translated.**
- Routing must honor configurable base URL / `basePath` (`NEXT_PUBLIC_BASE_URL`, `NEXT_PUBLIC_BASE_PATH`) for deployment behind a local HTTPS reverse proxy.

## Docker Networking & Deployment Topology

- Dedicated internal Docker network named `alfheim_task_net` connects `backend`, `frontend`, and `postgres`.
- **No host/dev ports exposed externally by default.**
- `backend/Dockerfile` and `frontend/Dockerfile` build separate images orchestrated by a root `compose.yaml` (introduced in the runtime scaffolding phase).
- External access is strictly through the local HTTPS reverse proxy on LAN/Tailscale/VPN; AlfheimTask is never exposed to the public internet.

## Authentication & Household Contract (Variant A)

- Single-household configuration via `HOUSEHOLD_SLUG` (e.g., `dobby`) in `.env`, paired with reverse-proxy user headers (`X-Forwarded-User`, fallback `X-Auth-Request-User`).
- Encapsulate identity resolution behind an explicit auth boundary in `backend/src/alfheim_task/core/` so full IAM / multi-household login can be added later without refactoring features.
- For local development without a reverse proxy, support `DEV_AUTH_BYPASS` (defaults to `false`). Application startup MUST reject `DEV_AUTH_BYPASS=true` whenever `APP_ENV=production`.

## Observability (OpenTelemetry)

- Instrument **logs, traces, and metrics** with OpenTelemetry, configured exclusively via `.env`.
- Use **push-based OTLP export** (or internal Docker network transport) so no additional inbound telemetry ports need to be exposed for Fluent Bit or collectors.

## Home Assistant Integration

- Local Proxmox network communication only.
- **Inbound:** Authenticated webhook/API trigger endpoint (verified via `.env` secret/token) that **idempotently** creates or updates chores.
- **Outbound (optional):** Authenticated webhook/action callback to Home Assistant when a linked chore is completed, controlled via `.env`.
