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
- **`scripts/proxmox-install.sh`** — Provision an unprivileged Debian 12 LXC (`nesting=1,keyctl=1`) on Proxmox VE, install Docker Engine + Compose v2, configure and validate `.env` (`0600`, production secret and `DEV_AUTH_BYPASS` guardrails), deploy `compose.yaml` on `alfheim_task_net` with zero exposed host ports, and run internal `/health`, `/ready`, and `/api/status` checks.
  - Standalone one-liner on a Proxmox VE host (defaults to `--ref main` and DHCP):
    ```sh
    curl -fsSL https://raw.githubusercontent.com/KroegerLeif/AlfheimTask/main/scripts/proxmox-install.sh | bash
    ```
  - Static IPv4 example (CIDR + gateway, optional DNS/VLAN):
    ```sh
    curl -fsSL https://raw.githubusercontent.com/KroegerLeif/AlfheimTask/main/scripts/proxmox-install.sh | bash -s -- \
      --ip-mode static --ip 192.168.10.50/24 --gateway 192.168.10.1 --dns 192.168.10.1
    ```
  - Preview without modifying Proxmox (`--dry-run`) or validate an existing `.env` (`--validate-env`):
    ```sh
    bash scripts/proxmox-install.sh --dry-run --non-interactive
    bash scripts/proxmox-install.sh --validate-env /path/to/.env
    ```
- **`scripts/test_proxmox_install.sh`** — Offline verification suite testing `proxmox-install.sh` syntax, DHCP/static IP validation, `0600` `.env` permissions, production guardrail rejections, and `--dry-run` / piped execution without requiring a Proxmox host:
  ```sh
  bash scripts/test_proxmox_install.sh
  ```
