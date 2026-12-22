# How-To: Database Migrations & Upgrades

AlfheimTask uses PostgreSQL (baseline pinned in [`versions.toml`](../../../versions.toml)) with SQLAlchemy async (`psycopg` v3) and Alembic migrations bundled inside the backend image (`/app/alembic.ini` and `/app/migrations`).

## Standard Upgrade Workflow (Backup-First)

Always back up PostgreSQL before applying new container images or schema migrations.

### 1. Back Up the Database

```sh
mkdir -p backups
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-alfheim_task}" -d "${POSTGRES_DB:-alfheim_task}" --format=custom > "backups/alfheim_task_$(date +%Y%m%d_%H%M%S).dump"
```

### 2. Pull the New Release Images

Update `BACKEND_IMAGE` and `FRONTEND_IMAGE` in `.env` to the target release tag from [`CHANGELOG.md`](../../../CHANGELOG.md), then pull:

```sh
docker compose pull
```

### 3. Run One-Shot Migrations Explicitly (Optional Pre-Flight)

Although `docker compose up -d` automatically runs `backend-migrate` before starting `backend` (`service_completed_successfully`), you can run and inspect the migration step manually first:

```sh
docker compose run --rm backend-migrate
```

To inspect the current Alembic revision without mutating the schema:

```sh
docker compose run --rm backend-migrate alembic current
docker compose run --rm backend-migrate alembic heads
```

### 4. Recreate Application Services

```sh
docker compose up -d
docker compose ps
```

## Rolling Back a Migration

If a release needs to be rolled back:

1. Stop `backend` and `frontend` so no writes occur:
   ```sh
   docker compose stop frontend backend
   ```
2. Either run a targeted reversible downgrade before switching tags:
   ```sh
   docker compose run --rm backend-migrate alembic downgrade -1
   ```
   **or** restore the `pg_dump` backup taken in Step 1:
   ```sh
   docker compose exec -T postgres pg_restore -U "${POSTGRES_USER:-alfheim_task}" -d "${POSTGRES_DB:-alfheim_task}" --clean --if-exists < backups/alfheim_task_<timestamp>.dump
   ```
3. Pin `BACKEND_IMAGE` and `FRONTEND_IMAGE` back to the previous tag and run `docker compose up -d`.

## Using an External PostgreSQL Instance

The default [`compose.yaml`](../../../compose.yaml) bundles `postgres:17-alpine` on `alfheim_task_net`. To use an existing external PostgreSQL server on your Proxmox network instead:

1. Point `DATABASE_URL` in `.env` at the external server using the async `psycopg` v3 dialect:
   ```dotenv
   DATABASE_URL=postgresql+psycopg://alfheim_task:<password>@db.internal.lan:5432/alfheim_task
   ```
2. Create an override file (for example `compose.external-db.yaml`) that disables the bundled `postgres` service and removes its `depends_on` health dependency on `backend-migrate` and `backend` (see [Reverse-Proxy & Compose Snippets](../reference/reverse-proxy-configs.md#optional-compose-override-external-postgresql)).
3. Run Compose with both files:
   ```sh
   docker compose -f compose.yaml -f compose.external-db.yaml up -d
   ```
