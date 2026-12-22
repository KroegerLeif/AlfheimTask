# AlfheimTask Documentation (English)

AlfheimTask is a self-hosted household chore and task dashboard built for **Wall Tablet** and **Mobile** views. It runs on a local Proxmox Docker host behind a private HTTPS reverse proxy (LAN/VPN only, no public internet exposure).

Runtime and container baselines live in [`versions.toml`](../../versions.toml), environment defaults live in [`.env.example`](../../.env.example), and release history is tracked in [`CHANGELOG.md`](../../CHANGELOG.md).

## Tutorials (Learning-Oriented)

- [First Proxmox Deployment](tutorials/first-proxmox-deployment.md) — Step-by-step walkthrough from cloning the repository to running the full stack behind a local HTTPS reverse proxy.

## How-To Guides (Goal-Oriented)

- [Configure the Local HTTPS Reverse Proxy](how-to/reverse-proxy.md) — Route subdomain or subpath (`NEXT_PUBLIC_BASE_PATH`) traffic, inject Variant A user headers, and expose `/mcp` and Home Assistant webhooks safely.
- [Connect Home Assistant](how-to/home-assistant.md) — Configure idempotent inbound triggers and optional outbound completion callbacks on the local Proxmox network.
- [Configure Push-Based OpenTelemetry (OTLP)](how-to/observability-otlp.md) — Ship logs, traces, and metrics over `http/protobuf` without exposing inbound telemetry ports.
- [Run Database Migrations & Upgrades](how-to/database-migrations-and-upgrades.md) — Back up PostgreSQL, upgrade GHCR images, run one-shot Alembic migrations, or point AlfheimTask at an external PostgreSQL instance.

## Reference (Technical Specifications)

- [Environment Variables](reference/environment-variables.md) — Complete `.env` catalog, defaults, and production validation guardrails.
- [API, MCP & Webhook Contracts](reference/api-mcp-webhooks.md) — Health probes, REST endpoints, mounted FastMCP tools, and inbound Home Assistant webhook schemas.
- [Reverse-Proxy & Compose Snippets](reference/reverse-proxy-configs.md) — Ready-to-adapt Caddy, Nginx, and Compose override configurations.

## Explanation (Architecture & Rationale)

- [Architecture Overview](explanation/architecture.md) — Feature-Driven Design boundaries, single-ASGI FastAPI + FastMCP, Variant A authentication, and `alfheim_task_net` isolation with topology diagrams.
