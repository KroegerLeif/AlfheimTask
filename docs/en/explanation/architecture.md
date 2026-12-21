# Explanation: Architecture & Design Rationale

This document explains why AlfheimTask is structured the way it is—covering its network topology, single-ASGI backend design, Feature-Driven Design (FDD) boundaries, and authentication model.

## Deployment & Network Topology

AlfheimTask runs on a local Proxmox Docker host inside a dedicated bridge network (`alfheim_task_net`) with **zero host ports exposed by default**. All external access enters through a local HTTPS reverse proxy reachable only on LAN/VPN.

```mermaid
flowchart TB
    subgraph LAN["Local Network / Tailscale / VPN"]
        Tablet["Wall Tablet & Mobile Browsers"]
        MCPClient["Local MCP Clients"]
        HA["Home Assistant\n(Local Proxmox LAN)"]
        OTel["OTel Collector / Fluent Bit\n(:4318 OTLP HTTP)"]
    end

    Proxy["Local HTTPS Reverse Proxy\n(TLS + Variant A User Header)"]

    subgraph Net["Docker Network: alfheim_task_net (Zero Host Ports)"]
        Frontend["frontend\nNext.js Standalone (:3000)\nNon-root · No DB/HA Secrets"]
        Backend["backend\nFastAPI + FastMCP (:8000)\nNon-root · Shared Services"]
        Migrate["backend-migrate\nOne-shot Alembic Runner"]
        Postgres[("postgres\nPostgreSQL 17\npostgres_data volume")]
    end

    Tablet -->|"HTTPS"| Proxy
    MCPClient -->|"HTTPS /mcp"| Proxy
    HA -->|"HTTPS POST /api/home-assistant/webhooks/trigger"| Proxy

    Proxy -->|"UI + BFF (/api/backend/*)\nX-Forwarded-User"| Frontend
    Proxy -->|"/mcp + HA webhook"| Backend

    Frontend -->|"Internal HTTP (INTERNAL_API_URL)\nAllowlisted BFF paths"| Backend
    Migrate -->|"alembic upgrade head"| Postgres
    Backend -->|"SQLAlchemy Async + psycopg v3"| Postgres
    Backend -.->|"Optional Outbound Callbacks\n(SSRF LAN Guardrails)"| HA
    Backend -->|"Push OTLP http/protobuf\nLogs, Traces, Metrics"| OTel
```

## Request & Webhook Flows

```mermaid
sequenceDiagram
    participant Browser as Wall Tablet / Mobile
    participant Proxy as Local HTTPS Proxy
    participant Frontend as Next.js BFF (frontend:3000)
    participant Backend as FastAPI + FastMCP (backend:8000)
    participant DB as PostgreSQL
    participant HA as Home Assistant

    Browser->>Proxy: POST /api/backend/api/chores/{id}/complete
    Proxy->>Frontend: Forward with trusted X-Forwarded-User
    Frontend->>Backend: POST http://backend:8000/api/chores/{id}/complete
    Backend->>DB: Record completion & advance recurrence
    Backend-->>Frontend: 200 OK (updated chore)
    Frontend-->>Browser: 200 OK (same-origin response)
    Backend--)HA: Async outbound callback (if enabled & linked)
```

## Key Architectural Decisions

### 1. Single-ASGI Backend (FastAPI + Mounted FastMCP)

FastMCP is mounted directly inside the FastAPI ASGI service (`MCP_MOUNT_PATH=/mcp`) instead of running as a second container:

- **Zero duplicated business logic:** Both REST routers and MCP tools invoke the exact same `application/` services and domain rules.
- **Shared infrastructure:** One connection pool, one Variant A auth boundary, one Home Assistant callback dispatcher, and one OpenTelemetry pipeline.
- **Lower homelab footprint:** Fewer containers, simpler Compose wiring, and synchronized releases.

### 2. Feature-Driven Design (FDD) & Single Source of Truth

Both `backend/` and `frontend/` are organized into vertical feature slices (`chores`, `home_assistant`) backed by slim cross-cutting `core/` and `shared/` modules. Backend Pydantic/FastAPI schemas are the single API contract; `scripts/sync_api_contract.py` generates TypeScript definitions into `frontend/src/shared/api/generated/schema.d.ts` offline, verified in CI to prevent schema drift.

### 3. Same-Origin Frontend BFF & Secret Isolation

The Next.js frontend never embeds `INTERNAL_API_URL`, database credentials, or Home Assistant tokens into browser bundles—or even into the frontend container's environment. Browser mutations travel to `/api/backend/*`, which forwards only allowlisted UI paths and Variant A identity headers to `backend:8000`. Inbound Home Assistant webhook endpoints stay blocked at the BFF layer and are routed directly to the backend with shared-secret verification.

### 4. Variant A Authentication Boundary

For a self-hosted single-household deployment behind an existing local reverse proxy (Authelia, Authentik, Caddy, or Nginx), pairing `HOUSEHOLD_SLUG` with a reverse-proxy user header avoids running a redundant user database while keeping every chore mutation attributed to a household member. Identity resolution is isolated inside `backend/src/alfheim_task/core/auth.py` so multi-household or full OIDC/IAM authentication can be introduced later without rewriting feature slices.

### 5. Push-Only OpenTelemetry

Exporting logs, traces, and metrics outbound via OTLP `http/protobuf` eliminates the need to expose scrape ports or attach log-tailing sidecars to Docker socket paths on Proxmox.

### 6. UI-Only Localization (`de` / `en`)

`next-intl` translates only interface chrome (`de` and `en`) without adding locale prefixes to URLs. Household-authored text (chore titles, notes, assignee names, automation rule names) is always rendered verbatim.
