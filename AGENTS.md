# AlfheimTask Agent Guide

`AGENTS.md` and `.ai/` are **strictly for AI agents and development workflows**. Human-facing documentation belongs in `docs/` (Diátaxis) and `README.md`.

## Non-Negotiable Invariants

1. **Dedicated Git Worktrees:** Always perform task work inside a dedicated sibling worktree at `../AlfheimTask-wt/<branch-slug>` branched from `dev`. Tear down the worktree and merged branch when finished.
2. **Branch Flow:** Only `dev` merges into `main` (via squash commit after green GitHub Actions CI). Feature, fix, and chore branches branch off `dev` and rebase onto `dev` before merging.
3. **Commit Hygiene:** Use strict Conventional Commits with **zero AI attribution** (no model, LLM, agent, or AI co-author trailers/references).
4. **No IDE Metadata or Secrets:** Never commit or push `.idea/`, `*.iml`, `.env`, or real credentials.
5. **Monorepo & Contracts:** Keep the 5 top-level folders (`backend/`, `frontend/`, `docs/`, `scripts/`, `.ai/`). Backend Pydantic/FastAPI schemas are the single source of truth; OpenAPI-to-TypeScript generation targets `frontend/src/shared/api/generated/` via `scripts/`.
6. **FDD & Single ASGI Backend:** Organize `backend/` and `frontend/` by Feature-Driven Design. Mount FastMCP inside the FastAPI ASGI service (single container, shared domain/application services, DI, and OpenTelemetry pipeline).
7. **Backend Language & Quality:** Write backend code and comments in English; comments explain **why**, never **what**. Use `uv`, `ruff`, `ty`, and `unittest`.
8. **Frontend i18n & Proxy Routing:** Use `pnpm` and `next-intl` for UI-only `de`/`en` localization (never translate user-created content) and honor configurable base URL / `basePath` behind the reverse proxy.
9. **Network, Telemetry & Auth Defaults:** Internal Docker network is `alfheim_task_net` with no externally exposed ports by default; OpenTelemetry uses push-based OTLP via `.env`; auth uses `HOUSEHOLD_SLUG` + proxy headers with `DEV_AUTH_BYPASS=false` by default (never enabled in production).
10. **Cost-Efficient Subagents:** Only spawn subagents when doing so reduces total context/token usage compared to working directly in the main session, with strictly disjoint file ownership.

## Rule Index

Load the relevant rule files from `.ai/rules/` before modifying code or workflows:

| File | Scope |
| --- | --- |
| `.ai/rules/git-workflow.md` | Branching, rebasing, Conventional Commits, `CHANGELOG.md` release notes, CI, forbidden files |
| `.ai/rules/worktree-lifecycle.md` | Mandatory worktree creation, isolation, and teardown checklist |
| `.ai/rules/architecture-fdd.md` | FDD layout, FastAPI + mounted FastMCP, Docker networking, OTel, Auth, Home Assistant |
| `.ai/rules/coding-standards.md` | Python (`uv`, `ruff`, `ty`, `unittest`, Alembic), TypeScript (`pnpm`, `next-intl`), `versions.toml` |
| `.ai/rules/subagents.md` | Cost-efficiency criteria, ownership boundaries, lock/port isolation, verification gate |
| `.ai/rules/stitch-workflow.md` | Future UI-phase guideline for Google Stitch MCP integration |
| `.ai/rules/docs-diataxis.md` | Future human-facing `docs/` Diátaxis structure, `en/` -> `de/` workflow, GitHub Pages |
| `.ai/templates/subagent-brief.md` | Standard handoff brief template for delegated subagent tasks |
