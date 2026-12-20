# Scripts

Repository automation and verification helpers live here.

## Available Scripts

- **`scripts/sync_api_contract.py`** — Offline OpenAPI-to-TypeScript contract sync. Builds the FastAPI OpenAPI schema without requiring PostgreSQL or OTLP and generates `frontend/src/shared/api/generated/schema.d.ts` via `openapi-typescript`.
  - Regenerate contract:
    ```sh
    uv run --directory backend python ../scripts/sync_api_contract.py
    ```
  - Verify contract is up to date (CI mode):
    ```sh
    uv run --directory backend python ../scripts/sync_api_contract.py --check
    ```
- **`scripts/check_versions.py`** — Verify `versions.toml` alignment across `backend/pyproject.toml`, `backend/.python-version`, `frontend/package.json`, Dockerfiles, and GitHub Actions workflows:
  ```sh
  uv run --no-project --python 3.13 python scripts/check_versions.py
  ```
