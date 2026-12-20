# How-To: Connect Home Assistant

AlfheimTask integrates with Home Assistant strictly over your local Proxmox / LAN network:

- **Inbound triggers:** Home Assistant calls `POST /api/home-assistant/webhooks/trigger` to idempotently create or reopen chores.
- **Outbound callbacks (optional):** When a chore linked to a Home Assistant rule is completed, AlfheimTask can call a Home Assistant webhook or service action asynchronously.

## Step 1: Configure Backend Environment Variables

Set the Home Assistant variables in `.env` (never exposed to the frontend container):

```dotenv
HA_BASE_URL=http://homeassistant.local:8123
HA_WEBHOOK_HEADER=X-HA-Webhook-Secret
HA_WEBHOOK_SECRET=<long-random-secret>
HA_ALLOW_AUTO_CREATE_RULES=false

# Optional outbound completion callbacks
HA_CALLBACK_ENABLED=false
HA_API_TOKEN=<ha-long-lived-access-token>
HA_CALLBACK_TIMEOUT_SECONDS=3.0
HA_CALLBACK_MAX_RETRIES=2
# Optional comma-separated allowlist if HA uses a non-RFC1918/custom hostname
HA_ALLOWED_HOSTS=
```

Restart the backend after changing `.env`:

```sh
docker compose up -d backend
```

> **SSRF Guardrails:** Outbound callbacks reject public internet hosts unless explicitly listed in `HA_ALLOWED_HOSTS`, keeping traffic confined to local/LAN addresses.

## Step 2: Register an Automation Rule in AlfheimTask

By default (`HA_ALLOW_AUTO_CREATE_RULES=false`), inbound webhooks only act on pre-registered rules so typos cannot create stray chores.

1. Open the **Automations** page (`/automations`) in the AlfheimTask UI.
2. Click **New Rule** and fill in:
   - **Rule name:** Human-readable label (e.g., `Vacuum dustbin full`).
   - **External key (`external_key`):** Stable identifier sent by Home Assistant (e.g., `vacuum.dustbin_full`).
   - **Default chore title:** Title used when creating a chore (e.g., `Empty vacuum dustbin`).
   - **Trigger action:** `ensure_open` (create or reopen) or `reopen_only` (only reopen a linked chore).
   - **Completion callback:** `none`, `webhook` (requires HA `webhook_id`), or `service` (requires `service_domain` and `service_name`).
3. Click **Dry Run** to verify the predicted outcome before triggering from Home Assistant.

## Step 3: Configure a Home Assistant `rest_command`

Add a `rest_command` entry to your Home Assistant `configuration.yaml` (store the secret in `secrets.yaml`):

```yaml
rest_command:
  alfheim_trigger_chore:
    url: "https://tasks.local/api/home-assistant/webhooks/trigger"
    method: POST
    headers:
      Content-Type: "application/json"
      X-HA-Webhook-Secret: !secret alfheim_webhook_secret
      Idempotency-Key: "{{ event_id }}"
    payload: >-
      {
        "external_key": "{{ external_key }}",
        "event_id": "{{ event_id }}",
        "source": "home_assistant",
        "due_in_minutes": {{ due_in_minutes | default(120) }}
      }
```

Example Home Assistant automation calling the command:

```yaml
alias: "AlfheimTask - Vacuum dustbin full"
trigger:
  - platform: state
    entity_id: binary_sensor.vacuum_dustbin_full
    to: "on"
action:
  - action: rest_command.alfheim_trigger_chore
    data:
      external_key: "vacuum.dustbin_full"
      event_id: "vacuum-dustbin-{{ now().strftime('%Y%m%d%H%M') }}"
      due_in_minutes: 60
```

> **Two-Layer Idempotency:** Replaying the same `Idempotency-Key` (or `event_id`) returns the previously recorded result without duplicating work, and triggering an already-open chore linked to the same `external_key` resolves as a safe `noop` unless `update_if_open: true` is sent.

## Step 4: Enable Optional Outbound Callbacks

To notify Home Assistant when a linked chore is marked done in AlfheimTask:

1. Create a Long-Lived Access Token in Home Assistant (required for `service` callbacks; optional for HA `webhook` callbacks).
2. Set `HA_CALLBACK_ENABLED=true` and `HA_API_TOKEN=<token>` in `.env`.
3. Configure the rule's callback (`webhook` or `service`) on `/automations`.
4. Complete the chore and inspect the rule's callback status and recent webhook events in the UI or via OTLP traces/metrics.
