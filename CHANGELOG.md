# Changelog

All notable changes to AlfheimTask are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
This file is the single source of truth for GitHub Release notes when `dev`
squash-merges into `main` and container images are published.

## [Unreleased]

## [0.1.1] - 2026-12-22

### Added
- Encrypted UI configuration for Home Assistant integration settings (`HA_BASE_URL`, `HA_API_TOKEN`, `HA_CALLBACK_ENABLED`, `HA_WEBHOOK_SECRET`) stored at rest in PostgreSQL (`ha_integration_settings`, reversible Alembic migration `20261222_0003`) using HKDF-SHA256 + AES-256-GCM keyed by `APP_ENCRYPTION_KEY`, with per-field DB-over-`.env` precedence, write-only masked UI inputs, SSRF guardrails, and immediate runtime effect without container restarts.
- Offline mock-Proxmox test coverage in `scripts/test_proxmox_install.sh` verifying local-first Debian 12 template reuse and clean `stdout` isolation during `pveam` downloads.

### Changed
- Simplified `scripts/proxmox-install.sh` interactive setup to an express flow with safe defaults (`OTEL_ENABLED=false`, `HA_CALLBACK_ENABLED=false`, auto-generated `POSTGRES_PASSWORD` and `APP_ENCRYPTION_KEY`), gating optional advanced prompts behind a single opt-in confirmation.
- Allowed blank `HA_WEBHOOK_SECRET` in `.env` for zero-Home-Assistant production installs while continuing to reject literal `"change-me"` placeholders and returning `503` on unconfigured inbound webhooks; allowed blank `APP_ENCRYPTION_KEY` in `.env`-only deployments while failing closed (`503`) on encrypted secret writes.

### Fixed
- Fixed Proxmox LXC provisioning failure (`ostemplate: value may only be 255 characters long`) in `scripts/proxmox-install.sh` by routing `log_info` and `pveam` output to `stderr`, checking local template storage before downloading, and validating the resolved template identifier prior to `pct create`.

## [0.1.0] - 2026-12-22

### Added
- Repository governance, AI agent rules (`.ai/` and `AGENTS.md`), and worktree workflow standards.
- Root configuration templates (`versions.toml`, `.env.example`, `LICENSE`, `README.md`, `CHANGELOG.md`).
- Feature-Driven Design (FDD) monorepo directory skeleton across `backend/`, `frontend/`, `scripts/`, and `docs/`.
- Backend dev tooling baseline (`uv` lockfile, `ruff`, `ty`, `unittest` smoke test), frontend `pnpm` baseline scripts, and `scripts/check_versions.py` version alignment check.
- Local `.pre-commit-config.yaml` hygiene and toolchain quality gates.
- GitHub Actions CI (`backend`, `frontend`, `governance`), `main` branch guard, release workflow (`CHANGELOG.md` releases and conditional GHCR image publishing), Dependabot configuration targeting `dev`, and security-only minor/patch auto-merge workflow.
- Post-release `main` -> `dev` sync procedure documented in `.ai/rules/git-workflow.md`.
- Backend foundation under `backend/` (`core/settings.py`, `core/errors.py`, `core/auth.py`, `core/telemetry.py`, `core/database.py`, `entrypoints/app.py`, `entrypoints/mcp.py`), async Alembic wiring (`backend/migrations/`), push-based OpenTelemetry (`http/protobuf`) for logs/traces/metrics with clean local fallback, mounted FastMCP `system_health` probe, and `unittest` coverage.
- First FDD backend feature slice (`features/chores/`) with household-scoped chores, timezone-aware recurrence schedules (`none`, `daily`, `weekly`, `monthly`, `interval_days`), completion history (`chore_completions`), initial reversible Alembic migration (`20261219_0001`), shared `ChoreService`, authenticated FastAPI endpoints under `API_BASE_PATH`, matching FastMCP tools, `ZoneInfo` validation for `TZ`, and `unittest` coverage.
- Home Assistant integration FDD feature slice (`features/home_assistant/`) and core outbound HTTP client boundary (`core/home_assistant.py`) with constant-time webhook secret verification (`HA_WEBHOOK_HEADER` + `Authorization: Bearer` fallback), pre-registered rule mappings and two-layer idempotency/deduplication ledger (`ha_automation_rules`, `ha_webhook_events`, reversible Alembic migration `20261220_0002`), non-blocking tracked `asyncio.Task` completion callbacks with SSRF/local-host guardrails, retries, and OpenTelemetry spans/metrics, shared REST endpoints and FastMCP tools, production secret guardrails, runtime `httpx` version pinning, and `unittest` coverage.
- Frontend foundation under `frontend/` (Next.js 15 App Router, React 19, TypeScript 5, Tailwind CSS v4, `pnpm@10` lockfile, `next-intl` UI-only `de`/`en` localization without URL locale prefixes, self-hosted `Outfit`/`Geist`/`Geist Mono` typography, and `lucide-react` icons).
- Offline FastAPI OpenAPI-to-TypeScript contract sync script (`scripts/sync_api_contract.py`) generating `frontend/src/shared/api/generated/schema.d.ts` with CI `--check` drift enforcement, plus `[frontend]` dependency version validation in `scripts/check_versions.py`.
- Reverse-proxy `NEXT_PUBLIC_BASE_PATH` routing, same-origin Next.js BFF proxy (`/api/backend/*`) forwarding allowlisted Variant A auth headers to `INTERNAL_API_URL`, live `/api/status` health/readiness indicator, and initial FDD feature shells (`features/chores/` Wall Tablet & Mobile views with personal tab and recurrence modal; `features/home-assistant/` rules, dry-run test, and webhook audit log) with Vitest & Testing Library coverage.
- Multi-stage non-root container definitions (`backend/Dockerfile` with `uv` frozen install, `tzdata`, `/health` probe, and Uvicorn `--factory` / Alembic entrypoint support; `frontend/Dockerfile` with `pnpm` standalone Next.js runtime, `NEXT_PUBLIC_*` build args, and `basePath`-aware `/api/status` probe).
- Proxmox Docker Compose stack (`compose.yaml`) orchestrating `postgres:17-alpine`, one-shot `backend-migrate` (`alembic upgrade head`), `backend`, and `frontend` on isolated internal network `alfheim_task_net` with zero exposed host ports and minimal non-secret frontend environment allowlisting, plus extended `scripts/check_versions.py` Compose/Dockerfile checks and scoped GHCR Buildx caches in `.github/workflows/release.yml`.
- Human-facing Diátaxis documentation under `docs/en/` (Proxmox tutorial, reverse-proxy/Home Assistant/OTLP/migration how-to guides, environment/API/MCP/proxy references, and architecture explanation with Mermaid diagrams) plus synced German entry point and Proxmox deployment tutorial under `docs/de/`.
- Proxmox VE LXC installer script (`scripts/proxmox-install.sh`) supporting standalone `curl | bash` or local execution, DHCP default and validated static IPv4 CIDR/gateway networking, `0600` `.env` generation with production secret/auth-bypass validation, public GHCR pull with `--build-local` fallback, `alfheim_task_net` isolation, automated internal `/health`, `/ready`, and `/api/status` checks, offline verification tests (`scripts/test_proxmox_install.sh`), and CI shell lint/test enforcement.

### Changed
- Decoupled frontend FDD feature boundaries by moving `SerializedLoadError` to `frontend/src/shared/api/errors.ts`, re-exporting `ChorePriority` from generated OpenAPI types in `homeAssistantAdapter.ts`, and adding a touch-friendly inline two-step confirmation before deleting Home Assistant automation rules.

### Fixed
- Mapped all backend and migration runtime variables through a shared `x-backend-environment` interpolation anchor in `compose.yaml` so `docker compose --env-file <path>` passes configuration consistently to `backend` and `backend-migrate` as well as `postgres` and `frontend`.
