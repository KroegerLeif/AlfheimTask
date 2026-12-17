# Coding Standards & Tooling

## Version Pinning

- `versions.toml` is the single source of truth for runtime, tool, database, and Docker base image baselines.
- Keep `backend/pyproject.toml`, `frontend/package.json`, Dockerfiles, and GitHub Actions workflows aligned with `versions.toml`.

## Backend (Python)

- **Package & environment manager:** `uv` (`backend/pyproject.toml` + `backend/uv.lock`).
- **Language & comments:** All code, identifiers, docstrings, log messages, and comments MUST be in **English**. Write comments only to explain **why** (non-obvious invariants, trade-offs, external constraints) — never restate **what** the code already says.
- **Linting & formatting:** `ruff check` and `ruff format --check` must pass with zero warnings/errors.
- **Type checking:** `ty` must pass cleanly; annotate all public functions, services, repositories, and schemas.
- **Testing:** Standard library `unittest` (`python -m unittest`). Mirror `core/` and `features/` under `backend/tests/`.
- **Persistence & Alembic:**
  - Use SQLAlchemy 2.x (async) with `psycopg` (v3) against PostgreSQL.
  - Before `v1.0.0`, Alembic exists as a structural placeholder (`backend/alembic.ini`, `backend/migrations/`).
  - **Starting at `v1.0.0` go-live**, strict migration discipline applies: every schema change requires a reviewed, reversible Alembic migration verified in CI.

## Frontend (TypeScript / Next.js)

- **Package manager:** `pnpm` (do not commit `package-lock.json` or `yarn.lock`).
- **Type safety:** Strict TypeScript (`strict: true`); rely on generated API types under `frontend/src/shared/api/generated/` instead of hand-duplicating backend DTOs.
- **i18n (`next-intl`):** Translate UI chrome only (`de` and `en`). Keep keys organized by feature/shared namespace; never pass user-authored content through translation lookup.
- **Routing:** Never hardcode root-relative assumptions that break under a configured reverse-proxy `basePath` or `NEXT_PUBLIC_BASE_URL`.
- **Responsive ergonomics:** Every view must account for both **Wall Tablet** (glanceable, high-contrast, touch-friendly targets) and **Mobile** (single-column, thumb-friendly actions).
