# AlfheimTask

Self-hosted household chore and task dashboard designed for **Wall Tablet** and **Mobile** views. AlfheimTask runs inside a dedicated Proxmox container using Docker Compose and PostgreSQL behind a local HTTPS reverse proxy (LAN/Tailscale/VPN only, no public internet exposure).

## Architecture Overview

- **Monorepo Layout (Feature-Driven Design)**
  - `backend/` — Python (`uv`), FastAPI, FastMCP (mounted in the same FastAPI ASGI service sharing domain/application services), PostgreSQL with SQLAlchemy 2.x (async) + `psycopg` v3 + Alembic, OpenTelemetry (push-based OTLP logs, traces, and metrics), `ruff`, `ty`, and `unittest`.
  - `frontend/` — Next.js (App Router), `pnpm`, Feature-Driven Design, `next-intl` UI-only localization (`de` and `en`; user-created content is never translated), configurable base URL for reverse-proxy routing.
  - `scripts/` — Repository automation, contract generation (FastAPI OpenAPI to TypeScript), and verification helpers.
  - `docs/` — Human-facing Diátaxis documentation ([English source of truth](docs/en/README.md), [incremental German docs](docs/de/README.md)).
- **Networking & Operations**
  - Services communicate internally on a dedicated Docker network (`alfheim_task_net`) via [`compose.yaml`](compose.yaml) with no host ports exposed externally by default.
  - External access is provided exclusively by a local HTTPS reverse proxy supplying user identity headers paired with `HOUSEHOLD_SLUG`.
  - Home Assistant integrates over the local Proxmox network via authenticated inbound idempotent chore triggers and optional outbound completion callbacks.

## Deployment & Documentation

- Start with the [First Proxmox Deployment Tutorial](docs/en/tutorials/first-proxmox-deployment.md) ([Deutsch](docs/de/tutorials/first-proxmox-deployment.md)).
- Browse the full [Documentation Index](docs/README.md) for reverse-proxy configs, Home Assistant setup, push-based OTLP observability, database migrations, and architecture diagrams.

## Configuration & Releases

- Runtime and toolchain baselines are pinned in [`versions.toml`](versions.toml).
- Environment configuration variables are documented in [`.env.example`](.env.example) and the [Environment Variables Reference](docs/en/reference/environment-variables.md).
- Release history is tracked in [`CHANGELOG.md`](CHANGELOG.md) and used as the single source for GitHub Release notes.

## License

Licensed under the [MIT License](LICENSE).
