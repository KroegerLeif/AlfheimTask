# Tutorial: Erste Proxmox-Bereitstellung

*Synchronisiert mit [`docs/en/tutorials/first-proxmox-deployment.md`](../../en/tutorials/first-proxmox-deployment.md).*

Dieses Tutorial führt Schritt für Schritt durch die erste Bereitstellung von AlfheimTask auf einer Proxmox-Debian/Ubuntu-VM mit Docker Engine und dem Docker-Compose-Plugin.

> **Sicherheitsgrenze:** AlfheimTask ist ausschließlich für den Betrieb im **LAN / Tailscale / VPN** hinter einem lokalen HTTPS-Reverse-Proxy ausgelegt. Die Standard-[`compose.yaml`](../../../compose.yaml) veröffentlicht **keine Host-Ports**.

## Voraussetzungen

- Eine Proxmox-VM (oder ein Docker-fähiger LXC) mit Docker Engine und `docker compose` v2.24+.
- Zugriff auf die privaten GHCR-Images (`ghcr.io/kroegerleif/alfheim-task-backend` und `ghcr.io/kroegerleif/alfheim-task-frontend`) oder ein lokaler Checkout zum Bauen auf dem Host.
- Ein lokaler HTTPS-Reverse-Proxy (z. B. Caddy, Nginx oder Traefik), der TLS terminiert und einen authentifizierten Benutzer-Header (`X-Forwarded-User` oder `X-Auth-Request-User`) setzt.

## Erforderliche Eingaben zum Start

Vor `docker compose up -d` müssen die Pflichtwerte in `.env` gesetzt werden. Vorgebaute GHCR-Images können direkt gepullt werden, sobald `main` veröffentlicht wurde (vor dem ersten Release alternativ lokal mit `docker compose build` bauen).

| Variable | Pflicht? | Standard / Beispiel | Hinweis |
| --- | --- | --- | --- |
| `APP_ENV` | Pflicht | `production` | Aktiviert strikte Prüfungen für Auth-Bypass und Geheimnisse. |
| `POSTGRES_PASSWORD` | Pflicht | *(starkes Passwort erzeugen)* | Passwort für den mitgelieferten `postgres:17-alpine`-Dienst. |
| `DATABASE_URL` | Pflicht | `postgresql+psycopg://alfheim_task:<passwort>@postgres:5432/alfheim_task` | Muss zu `POSTGRES_USER`, `POSTGRES_PASSWORD` und `POSTGRES_DB` passen. |
| `HA_WEBHOOK_SECRET` | Pflicht | *(starkes Geheimnis erzeugen)* | Das Backend verweigert bei `production` leere Werte oder `change-me`. |
| `HOUSEHOLD_SLUG` | Pflicht | `dobby` | Kleinbuchstaben-Kennung für den eigenen Haushalt. |
| `NEXT_PUBLIC_BASE_URL` | Pflicht | `https://tasks.local` | Externe LAN/VPN-HTTPS-Adresse deines Reverse-Proxys. |
| `TZ` | Optional | `Europe/Berlin` | Über `ZoneInfo` validiert; steuert Wiederholungsregeln. |
| `BACKEND_IMAGE` / `FRONTEND_IMAGE` | Optional | `ghcr.io/kroegerleif/alfheim-task-*:latest` | Direkt von GHCR pullbar nach Release auf `main`; in Produktion auf ein Release-Tag (z. B. `:v1.0.0`) pinnen. |
| `NEXT_PUBLIC_BASE_PATH` | Optional | *(leer)* | Leer lassen für Subdomain-Betrieb; für Unterpfad (z. B. `/tasks`) setzen und `docker compose build frontend` ausführen. |
| `NEXT_PUBLIC_DEFAULT_LOCALE` | Optional | `de` | Sprache der Oberfläche (`de` oder `en`); übersetzt nie Aufgabeninhalte. |
| `OTEL_ENABLED` / `OTEL_EXPORTER_OTLP_ENDPOINT` | Optional | `true` / `http://otel-collector:4318` | Auf `OTEL_ENABLED=false` setzen, falls noch kein OTLP-Collector läuft. |
| `HA_CALLBACK_ENABLED` / `HA_API_TOKEN` | Optional | `false` / *(ungenutzt bei false)* | Echten Home-Assistant-Token nur setzen, wenn ausgehende Callbacks aktiviert werden. |

## Schritt 1: Verzeichnis vorbereiten

Repository auf dem Proxmox-Docker-Host klonen (oder `compose.yaml` und `.env.example` nach `/opt/alfheim-task` kopieren):

```sh
git clone https://github.com/KroegerLeif/AlfheimTask.git /opt/alfheim-task
cd /opt/alfheim-task
cp .env.example .env
chmod 600 .env
```

## Schritt 2: `.env` für Produktion konfigurieren

Alle Platzhalter in `.env` ersetzen, mindestens:

```dotenv
APP_ENV=production
TZ=Europe/Berlin

BACKEND_IMAGE=ghcr.io/kroegerleif/alfheim-task-backend:latest
FRONTEND_IMAGE=ghcr.io/kroegerleif/alfheim-task-frontend:latest

HOUSEHOLD_SLUG=dobby
AUTH_USER_HEADER=X-Forwarded-User
AUTH_FALLBACK_USER_HEADER=X-Auth-Request-User
DEV_AUTH_BYPASS=false

POSTGRES_DB=alfheim_task
POSTGRES_USER=alfheim_task
POSTGRES_PASSWORD=<starkes-passwort-erzeugen>
DATABASE_URL=postgresql+psycopg://alfheim_task:<starkes-passwort-erzeugen>@postgres:5432/alfheim_task

NEXT_PUBLIC_BASE_URL=https://tasks.local
NEXT_PUBLIC_BASE_PATH=
INTERNAL_API_URL=http://backend:8000
NEXT_PUBLIC_DEFAULT_LOCALE=de

HA_WEBHOOK_SECRET=<starkes-geheimnis-erzeugen>
```

> **Produktionsschutz:** Bei `APP_ENV=production` verweigert das Backend den Start, falls `DEV_AUTH_BYPASS=true` gesetzt ist, `HA_WEBHOOK_SECRET` leer oder `change-me` bleibt oder bei `HA_CALLBACK_ENABLED=true` kein echtes `HA_API_TOKEN` gesetzt wurde.

## Schritt 3: Bei GHCR anmelden (oder lokal bauen)

Für vorgebaute Images aus der GitHub Container Registry:

```sh
echo "<github-pat-mit-read-packages>" | docker login ghcr.io -u <github-benutzername> --password-stdin
docker compose pull
```

Alternativ lokal bauen (erforderlich, falls `NEXT_PUBLIC_BASE_PATH` für einen Unterpfad wie `/tasks` gesetzt wird):

```sh
docker compose build
```

## Schritt 4: Konfiguration prüfen und Stack starten

```sh
docker compose config --quiet
docker compose up -d
```

Startreihenfolge im internen Netzwerk `alfheim_task_net`:

1. `postgres` startet und meldet `healthy` über `pg_isready`.
2. `backend-migrate` führt `alembic upgrade head` einmalig aus und beendet sich mit Code `0`.
3. `backend` startet FastAPI + gemountetes FastMCP nach erfolgreichem Migrationslauf.
4. `frontend` startet Next.js (`standalone`), sobald `backend` gesund ist.

## Schritt 5: Internen Zustand ohne offene Host-Ports prüfen

```sh
docker compose ps
docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/ready').read().decode())"
docker compose exec frontend node -e "fetch('http://127.0.0.1:3000/api/status').then(r=>r.text()).then(console.log)"
```

Erwartete Antworten:
- `/health` -> `{"status":"ok",...}`
- `/ready` -> `{"status":"ready","database":"ok"}`
- `/api/status` -> `{"state":"online","backendReachable":true,"databaseReady":true,...}`

## Schritt 6: Lokalen HTTPS-Reverse-Proxy anbinden

Verbinde deinen lokalen Reverse-Proxy mit dem Docker-Netzwerk `alfheim_task_net` und leite UI-Anfragen an `frontend:3000` sowie `/mcp` und Home-Assistant-Webhooks an `backend:8000` weiter. Details und Vorlagen stehen im [Reverse-Proxy-Leitfaden (EN)](../../en/how-to/reverse-proxy.md) und den [Konfigurationsvorlagen (EN)](../../en/reference/reverse-proxy-configs.md).
