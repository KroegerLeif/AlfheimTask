# AlfheimTask

Self-hosted household chore and task dashboard designed for **Wall Tablet** and **Mobile** views. AlfheimTask runs inside a dedicated Proxmox container using Docker Compose and PostgreSQL behind a local HTTPS reverse proxy (LAN/Tailscale/VPN only, no public internet exposure).

## Architecture Overview

- **Monorepo Layout (Feature-Driven Design)**
  - `backend/` — Python (`uv`), FastAPI, FastMCP (mounted in the same FastAPI ASGI service sharing domain/application services), PostgreSQL with SQLAlchemy 2.x (async) + `psycopg` v3 + Alembic, OpenTelemetry (push-based OTLP logs, traces, and metrics), `ruff`, `ty`, and `unittest`.
  - `frontend/` — Next.js (App Router), `pnpm`, Feature-Driven Design, `next-intl` UI-only localization (`de` and `en`; user-created content is never translated), configurable base URL for reverse-proxy routing.
  - `scripts/` — Repository automation, contract generation (FastAPI OpenAPI to TypeScript), and verification helpers.
  - `docs/` — Human-facing Diátaxis documentation (`docs/en/` source of truth, `docs/de/` incremental; published to GitHub Pages in a later phase).
- **Networking & Operations**
  - Services communicate internally on a dedicated Docker network (`alfheim_task_net`) with no host ports exposed externally by default.
  - External access is provided exclusively by a local HTTPS reverse proxy supplying user identity headers paired with `HOUSEHOLD_SLUG`.
  - Home Assistant integrates over the local Proxmox network via authenticated inbound idempotent chore triggers and optional outbound completion callbacks.

## Configuration & Releases

- Runtime and toolchain baselines are pinned in `versions.toml`.
- Environment configuration variables are documented in `.env.example`.
- Release history is tracked in `CHANGELOG.md` and used as the single source for GitHub Release notes.

## License

Licensed under the [MIT License](LICENSE).
