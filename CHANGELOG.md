# Changelog

All notable changes to AlfheimTask are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
This file is the single source of truth for GitHub Release notes when `dev`
squash-merges into `main` and container images are published.

## [Unreleased]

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
