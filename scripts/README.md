# Scripts

Repository automation and verification helpers live here.

## Planned Scripts

- **OpenAPI-to-TypeScript contract sync:** Export the FastAPI OpenAPI schema from `backend/` and generate TypeScript types/client definitions into `frontend/src/shared/api/generated/`.
- **Version baseline check:** Verify `versions.toml` alignment across `backend/pyproject.toml`, `frontend/package.json`, Dockerfiles, and GitHub Actions workflows.
- **Worktree & verification helpers:** Standardized checks for backend (`ruff`, `ty`, `unittest`) and frontend (`pnpm` lint, typecheck, build).
