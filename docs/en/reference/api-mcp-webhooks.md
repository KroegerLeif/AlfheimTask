# Reference: API, MCP & Webhook Contracts

FastAPI and FastMCP run inside the same ASGI backend service (`backend:8000`) and delegate to the same feature application services. All endpoints below assume default `API_BASE_PATH=/api` and `MCP_MOUNT_PATH=/mcp`.

## Health & Readiness Probes

| Method & Path | Auth | Response | Purpose |
| --- | --- | --- | --- |
| `GET /health` | None | `200 OK` (`{"status":"ok","service":...,"version":...,"environment":...}`) | Container liveness check (does not query PostgreSQL). |
| `GET /ready` | None | `200 OK` (`{"status":"ready","database":"ok"}`) or `503 Service Unavailable` | Database connectivity readiness probe. |
| `GET /api/status` *(Frontend)* | None | `200 OK` (`{"state":"online"|"degraded"|"offline",...}`) | Frontend liveness and aggregated backend/DB status indicator. |

## REST API Endpoints (Variant A Auth)

Requires `AUTH_USER_HEADER` (default `X-Forwarded-User`) or `AUTH_FALLBACK_USER_HEADER` (`X-Auth-Request-User`). Browser UI requests pass through the frontend same-origin BFF (`/api/backend/*`), which allowlists only UI endpoints and blocks inbound webhook routes.

### Chores (`/api/chores`)

| Method & Path | Summary |
| --- | --- |
| `GET /api/chores` | List household chores (`status`, `assignee`, `priority`, `include_archived`, `limit`, `offset`). |
| `POST /api/chores` | Create a chore with optional recurrence schedule (`none`, `daily`, `weekly`, `monthly`, `interval_days`). |
| `GET /api/chores/{chore_id}` | Fetch a single chore by UUID. |
| `PATCH /api/chores/{chore_id}` | Update chore attributes or recurrence rule. |
| `POST /api/chores/{chore_id}/complete` | Complete a chore, record completion history, advance recurring schedule, and enqueue any linked HA callback. |
| `POST /api/chores/{chore_id}/reopen` | Reopen a completed chore. |
| `DELETE /api/chores/{chore_id}` | Archive (soft-delete) a chore. |
| `GET /api/chores/{chore_id}/completions` | List completion history for a chore. |

### Home Assistant Rules & Audit (`/api/home-assistant`)

| Method & Path | Auth | Summary |
| --- | --- | --- |
| `GET /api/home-assistant/rules` | Variant A | List automation rules (`enabled`, `chore_id`, `limit`, `offset`). |
| `POST /api/home-assistant/rules` | Variant A | Register a new automation rule mapping an `external_key` to a chore template and optional callback. |
| `GET /api/home-assistant/rules/{rule_id}` | Variant A | Fetch a rule by UUID. |
| `PATCH /api/home-assistant/rules/{rule_id}` | Variant A | Update rule configuration or pause/enable it. |
| `DELETE /api/home-assistant/rules/{rule_id}` | Variant A | Delete a rule (`204 No Content`). |
| `POST /api/home-assistant/rules/{rule_id}/test` | Variant A | Execute a dry-run (or live test) of a rule. |
| `GET /api/home-assistant/events` | Variant A | List inbound webhook audit events (`limit`, `offset`). |
| `POST /api/home-assistant/webhooks/trigger` | Webhook Secret | Idempotent inbound Home Assistant trigger (see payload below). |

## Inbound Home Assistant Webhook Payload

`POST /api/home-assistant/webhooks/trigger`

Required headers:
- `Content-Type: application/json`
- `X-HA-Webhook-Secret: <HA_WEBHOOK_SECRET>` (or `Authorization: Bearer <HA_WEBHOOK_SECRET>`)
- Optional `Idempotency-Key: <unique-event-id>` (overrides `event_id` if both are present)

Request JSON (`extra="forbid"`):

```json
{
  "external_key": "vacuum.dustbin_full",
  "event_id": "vacuum-20261220-1800",
  "source": "home_assistant",
  "title": "Empty vacuum dustbin",
  "description": "Living room vacuum reported a full bin",
  "priority": "high",
  "assignee": "Lena",
  "due_in_minutes": 60,
  "update_if_open": false,
  "allow_auto_create": false
}
```

Only `external_key` is required; all other fields are optional overrides over the registered rule defaults.

## Mounted FastMCP Endpoint (`/mcp`)

The FastMCP server is mounted at `${MCP_MOUNT_PATH}` (`/mcp`) and enforces the same Variant A proxy user headers on feature tools.

| Tool Name | Category |
| --- | --- |
| `system_health` | Read-only service & household status probe |
| `chores_list`, `chores_get`, `chores_create`, `chores_update`, `chores_complete`, `chores_reopen`, `chores_archive`, `chores_list_completions` | Chores lifecycle & history |
| `ha_rules_list`, `ha_rules_get`, `ha_rules_create`, `ha_rules_update`, `ha_rules_delete`, `ha_rules_test`, `ha_events_list` | Home Assistant rule & event inspection |
