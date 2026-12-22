# Reference: Reverse-Proxy & Compose Snippets

Adapt these reference configurations to match your local domain, TLS certificate provider, and authentication middleware (Authelia, Authentik, ForwardAuth, or mTLS).

> **Security Reminder:** Always remove incoming `X-Forwarded-User` and `X-Auth-Request-User` headers from untrusted clients before setting the authenticated user header.

## Caddy: Dedicated Subdomain (`https://tasks.local`)

Assumes Caddy is attached to `alfheim_task_net` and `NEXT_PUBLIC_BASE_PATH` is empty.

```caddyfile
tasks.local {
    # 1. Home Assistant inbound webhook (LAN/HA host IP allowlist; authenticated via HA_WEBHOOK_SECRET)
    @ha_webhook {
        path /api/home-assistant/webhooks/trigger
        remote_ip 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12
    }
    handle @ha_webhook {
        reverse_proxy backend:8000 {
            header_up -X-Forwarded-User
            header_up -X-Auth-Request-User
        }
    }

    # Block webhook endpoint from non-LAN clients even inside VPN
    handle /api/home-assistant/webhooks/trigger {
        respond 403
    }

    # 2. FastMCP endpoint (replace forward_auth target with your local auth provider)
    handle /mcp* {
        forward_auth authelia:9091 {
            uri /api/authz/forward-auth
            copy_headers Remote-User>X-Forwarded-User
        }
        reverse_proxy backend:8000 {
            header_up -X-Auth-Request-User
            flush_interval -1
        }
    }

    # 3. Frontend Next.js UI and BFF proxy (/api/backend/*, /api/status)
    handle {
        forward_auth authelia:9091 {
            uri /api/authz/forward-auth
            copy_headers Remote-User>X-Forwarded-User
        }
        reverse_proxy frontend:3000 {
            header_up -X-Auth-Request-User
        }
    }
}
```

## Caddy: Subpath Deployment (`https://home.local/tasks`)

Requires rebuilding the frontend image with `NEXT_PUBLIC_BASE_PATH=/tasks` in `.env` (`docker compose build frontend`). Notice `handle_path` strips `/tasks` for `backend:8000`, while `handle` preserves `/tasks` for `frontend:3000`.

```caddyfile
home.local {
    handle_path /tasks/api/home-assistant/webhooks/trigger {
        @lan remote_ip 192.168.0.0/16 10.0.0.0/8 172.16.0.0/12
        handle @lan {
            rewrite * /api/home-assistant/webhooks/trigger
            reverse_proxy backend:8000 {
                header_up -X-Forwarded-User
                header_up -X-Auth-Request-User
            }
        }
        handle {
            respond 403
        }
    }

    handle_path /tasks/mcp* {
        forward_auth authelia:9091 {
            uri /api/authz/forward-auth
            copy_headers Remote-User>X-Forwarded-User
        }
        rewrite * /mcp{path}
        reverse_proxy backend:8000 {
            header_up -X-Auth-Request-User
            flush_interval -1
        }
    }

    handle /tasks* {
        forward_auth authelia:9091 {
            uri /api/authz/forward-auth
            copy_headers Remote-User>X-Forwarded-User
        }
        reverse_proxy frontend:3000 {
            header_up -X-Auth-Request-User
        }
    }
}
```

## Nginx: Dedicated Subdomain (`https://tasks.local`)

Assumes an upstream auth subrequest (`auth_request /_auth;`) populates `$auth_user`.

```nginx
server {
    listen 443 ssl http2;
    server_name tasks.local;

    # TLS config omitted; use your local CA or Let's Encrypt DNS-01 certs.

    # 1. Home Assistant inbound webhook (restrict to HA host IP)
    location = /api/home-assistant/webhooks/trigger {
        allow 192.168.0.0/16;
        allow 10.0.0.0/8;
        deny all;

        proxy_pass http://backend:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-User "";
        proxy_set_header X-Auth-Request-User "";
    }

    # 2. Mounted FastMCP endpoint (streaming friendly)
    location /mcp {
        auth_request /_auth;
        auth_request_set $auth_user $upstream_http_remote_user;

        proxy_pass http://backend:8000;
        proxy_http_version 1.1;
        proxy_buffering off;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-User $auth_user;
        proxy_set_header X-Auth-Request-User "";
    }

    # 3. Frontend UI and BFF proxy
    location / {
        auth_request /_auth;
        auth_request_set $auth_user $upstream_http_remote_user;

        proxy_pass http://frontend:3000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-User $auth_user;
        proxy_set_header X-Auth-Request-User "";
    }
}
```

## Optional Compose Override: External Proxy and OTel Networks

Keep overrides in a separate file (do **not** name it `compose.override.yaml` in Git so defaults stay locked down) and pass `-f` explicitly:

```yaml
# compose.proxmox.yaml
services:
  frontend:
    networks:
      - alfheim_task_net
      - proxy_net
  backend:
    networks:
      - alfheim_task_net
      - proxy_net
      - observability_net

networks:
  proxy_net:
    external: true
  observability_net:
    external: true
```

Run with:

```sh
docker compose -f compose.yaml -f compose.proxmox.yaml up -d
```

## Optional Compose Override: External PostgreSQL

If PostgreSQL runs outside this Compose stack, set `DATABASE_URL` in `.env` and apply an override that disables the bundled `postgres` service:

```yaml
# compose.external-db.yaml
services:
  postgres:
    profiles: ["disabled"]

  backend-migrate:
    depends_on: !reset []

  backend:
    depends_on: !override
      backend-migrate:
        condition: service_completed_successfully
```

Run with:

```sh
docker compose -f compose.yaml -f compose.external-db.yaml up -d
```
