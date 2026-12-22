#!/usr/bin/env bash
# Provision an unprivileged Debian 12 LXC on Proxmox VE and deploy AlfheimTask.

set -Eeuo pipefail

readonly REPO_OWNER="KroegerLeif"
readonly REPO_NAME="AlfheimTask"
readonly REPO_URL="https://github.com/${REPO_OWNER}/${REPO_NAME}.git"
readonly DEFAULT_BACKEND_REPO="ghcr.io/kroegerleif/alfheim-task-backend"
readonly DEFAULT_FRONTEND_REPO="ghcr.io/kroegerleif/alfheim-task-frontend"

CTID=""
CT_HOSTNAME="alfheim-task"
CORES="2"
MEMORY_MB="2048"
DISK_GB="16"
STORAGE=""
TEMPLATE_STORAGE="local"
BRIDGE="vmbr0"
VLAN_TAG=""

IP_MODE=""
IP_MODE_EXPLICIT="false"
STATIC_IP=""
GATEWAY=""
DNS_SERVERS=""

INSTALL_DIR="/opt/alfheim-task"
REPO_REF="main"
REPO_REF_EXPLICIT="false"
IMAGE_TAG="latest"
BUILD_LOCAL="false"
GHCR_USER=""
GHCR_TOKEN_ENV=""

ENV_FILE_INPUT=""
VALIDATE_ENV_ONLY=""
DRY_RUN="false"
NON_INTERACTIVE="false"
WRITE_ENV_PATH=""

TEMP_DIR=""

cleanup() {
  if [[ -n "$TEMP_DIR" && -d "$TEMP_DIR" ]]; then
    rm -rf "$TEMP_DIR"
  fi
}

trap cleanup EXIT

log_info() {
  # Route informational logs to stderr so command substitutions only capture return values.
  printf '[INFO] %s\n' "$*" >&2
}

log_warn() {
  printf '[WARN] %s\n' "$*" >&2
}

log_error() {
  printf '[ERROR] %s\n' "$*" >&2
}

die() {
  log_error "$*"
  exit 1
}

usage() {
  cat <<'EOF'
AlfheimTask Proxmox VE LXC Installer

Usage:
  scripts/proxmox-install.sh [OPTIONS]

Standalone one-liner (defaults to --ref main and DHCP):
  curl -fsSL https://raw.githubusercontent.com/KroegerLeif/AlfheimTask/main/scripts/proxmox-install.sh | bash
  curl -fsSL https://raw.githubusercontent.com/KroegerLeif/AlfheimTask/main/scripts/proxmox-install.sh | bash -s -- --ip-mode static --ip 192.168.10.50/24 --gateway 192.168.10.1

LXC Provisioning Options:
  --ctid <id>                  Proxmox LXC ID (>= 100; default: next free CTID)
  --hostname <name>            LXC hostname (default: alfheim-task)
  --cores <n>                  vCPU cores (default: 2)
  --memory <MB>                Memory in MiB (default: 2048)
  --disk <GB>                  Root filesystem size in GiB (default: 16)
  --storage <pool>             Proxmox storage pool for container rootfs (default: auto-detected)
  --template-storage <pool>    Proxmox storage pool for LXC templates (default: local)
  --bridge <vmbr>              Network bridge (default: vmbr0)
  --vlan <tag>                 Optional VLAN tag (1-4094)

Network / IP Options:
  --ip-mode <dhcp|static>      IP assignment mode (default: dhcp, or static when --ip is set)
  --ip <CIDR>                  Static IPv4 CIDR (e.g. 192.168.10.50/24; requires --gateway)
  --gateway <IP>               Static IPv4 gateway (e.g. 192.168.10.1)
  --dns <IPs>                  Optional DNS server(s), space-separated

Deployment & Image Options:
  --install-dir <path>         Target directory inside the LXC (default: /opt/alfheim-task)
  --ref <git-ref>              Git branch or tag for compose.yaml/.env.example (default: main)
  --image-tag <tag>            GHCR image tag for backend/frontend (default: latest)
  --build-local                Clone repository inside LXC and build images locally instead of GHCR pull
  --ghcr-user <user>           Optional GitHub username if pulling private GHCR images
  --ghcr-token-env <VAR>       Environment variable holding a GHCR token (never pass tokens as CLI args)
  --env-file <path>            Use and validate an existing .env file instead of prompting

Execution & Testing Options:
  --non-interactive            Fail instead of prompting when required values are missing
  --dry-run                    Validate inputs and print provisioning/compose plan without modifying Proxmox
  --write-env <path>           Write generated .env to a local path (useful with --dry-run)
  --validate-env <path>        Validate an existing .env file against AlfheimTask rules and exit
  -h, --help                   Show this help message
EOF
}

is_truthy() {
  local raw="${1:-}"
  local lowered
  lowered="$(printf '%s' "$raw" | tr '[:upper:]' '[:lower:]')"
  case "$lowered" in
    true|1|yes|on) return 0 ;;
    *) return 1 ;;
  esac
}

is_literal_placeholder() {
  local raw="${1:-}"
  local trimmed lowered
  trimmed="$(trim_whitespace "$raw")"
  lowered="$(printf '%s' "$trimmed" | tr '[:upper:]' '[:lower:]')"
  [[ "$lowered" == "change-me" ]]
}

is_placeholder_secret() {
  local raw="${1:-}"
  local trimmed
  trimmed="$(trim_whitespace "$raw")"
  [[ -z "$trimmed" ]] || is_literal_placeholder "$trimmed"
}

trim_whitespace() {
  local value="${1:-}"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  printf '%s' "$value"
}

is_positive_int() {
  [[ "${1:-}" =~ ^[1-9][0-9]*$ ]]
}

validate_ipv4() {
  local ip="${1:-}"
  if [[ ! "$ip" =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]]; then
    return 1
  fi
  local octet
  for octet in "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}" "${BASH_REMATCH[4]}"; do
    # Reject leading zeros (e.g. 010) to avoid octal ambiguity across networking tools.
    if [[ ${#octet} -gt 1 && "${octet:0:1}" == "0" ]]; then
      return 1
    fi
    if (( octet < 0 || octet > 255 )); then
      return 1
    fi
  done
  return 0
}

validate_ipv4_cidr() {
  local cidr="${1:-}"
  if [[ "$cidr" != */* ]]; then
    return 1
  fi
  local ip="${cidr%/*}"
  local prefix="${cidr#*/}"
  if ! validate_ipv4 "$ip"; then
    return 1
  fi
  if [[ ! "$prefix" =~ ^[0-9]{1,2}$ ]]; then
    return 1
  fi
  if (( prefix < 1 || prefix > 32 )); then
    return 1
  fi
  return 0
}

validate_hostname() {
  local host="${1:-}"
  [[ "$host" =~ ^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$ ]]
}

normalize_mount_path() {
  local raw="${1:-}"
  local value
  value="$(trim_whitespace "$raw")"
  if [[ -z "$value" ]]; then
    printf ''
    return 0
  fi
  if [[ "$value" != /* ]]; then
    value="/${value}"
  fi
  while [[ ${#value} -gt 1 && "$value" == */ ]]; do
    value="${value%/}"
  done
  printf '%s' "$value"
}

generate_secret() {
  local num_bytes="${1:-24}"
  # Hex encoding guarantees URL-safe characters for DATABASE_URL without percent-encoding drift.
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex "$num_bytes"
  elif [[ -r /dev/urandom ]]; then
    od -An -tx1 -N"$num_bytes" /dev/urandom | tr -d ' \n'
    printf '\n'
  else
    die "Unable to generate a cryptographically secure secret (openssl and /dev/urandom unavailable)."
  fi
}

can_prompt() {
  [[ "$NON_INTERACTIVE" == "false" && -r /dev/tty && -w /dev/tty ]]
}

prompt_value() {
  local label="$1"
  local default_val="${2:-}"
  local result=""

  if ! can_prompt; then
    printf '%s' "$default_val"
    return 0
  fi

  # Read from /dev/tty so interactive prompts still work under `curl ... | bash`.
  if [[ -n "$default_val" ]]; then
    printf '%s [%s]: ' "$label" "$default_val" >/dev/tty
  else
    printf '%s: ' "$label" >/dev/tty
  fi
  IFS= read -r result </dev/tty || true
  result="$(trim_whitespace "$result")"
  if [[ -z "$result" ]]; then
    printf '%s' "$default_val"
  else
    printf '%s' "$result"
  fi
}

prompt_secret() {
  local label="$1"
  local allow_autogen="${2:-true}"
  local result=""

  if ! can_prompt; then
    if [[ "$allow_autogen" == "true" ]]; then
      generate_secret
      return 0
    fi
    printf ''
    return 0
  fi

  if [[ "$allow_autogen" == "true" ]]; then
    printf '%s (leave blank to auto-generate): ' "$label" >/dev/tty
  else
    printf '%s: ' "$label" >/dev/tty
  fi
  IFS= read -rs result </dev/tty || true
  printf '\n' >/dev/tty
  result="$(trim_whitespace "$result")"
  if [[ -z "$result" && "$allow_autogen" == "true" ]]; then
    generate_secret
  else
    printf '%s' "$result"
  fi
}

prompt_yes_no() {
  local label="$1"
  local default_answer="${2:-n}"
  local hint="[y/N]"
  if [[ "$default_answer" == "y" ]]; then
    hint="[Y/n]"
  fi

  if ! can_prompt; then
    if [[ "$default_answer" == "y" ]]; then
      return 0
    fi
    return 1
  fi

  local answer=""
  while true; do
    printf '%s %s: ' "$label" "$hint" >/dev/tty
    IFS= read -r answer </dev/tty || true
    answer="$(printf '%s' "$(trim_whitespace "$answer")" | tr '[:upper:]' '[:lower:]')"
    if [[ -z "$answer" ]]; then
      answer="$default_answer"
    fi
    case "$answer" in
      y|yes) return 0 ;;
      n|no) return 1 ;;
      *) printf 'Please enter y or n.\n' >/dev/tty ;;
    esac
  done
}

# Read a key from a dotenv file without sourcing untrusted shell syntax.
read_env_value() {
  local env_path="$1"
  local target_key="$2"
  local found=""
  local line key value val_len

  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    [[ -z "$line" || "$line" =~ ^[[:space:]]*# ]] && continue
    [[ "$line" != *=* ]] && continue
    key="$(trim_whitespace "${line%%=*}")"
    key="${key#export }"
    key="$(trim_whitespace "$key")"
    if [[ "$key" == "$target_key" ]]; then
      value="${line#*=}"
      value="$(trim_whitespace "$value")"
      if [[ "$value" == \"*\" && "$value" == *\" && ${#value} -ge 2 ]]; then
        val_len=${#value}
        value="${value:1:val_len-2}"
      elif [[ "$value" == \'*\' && "$value" == *\' && ${#value} -ge 2 ]]; then
        val_len=${#value}
        value="${value:1:val_len-2}"
      fi
      found="$value"
    fi
  done < "$env_path"

  printf '%s' "$found"
}

# Rewrite keys line-by-line to avoid sed delimiter and ampersand expansion bugs with secrets.
upsert_env_value() {
  local env_path="$1"
  local target_key="$2"
  local new_value="$3"
  local tmp_file
  tmp_file="$(mktemp "${TEMP_DIR}/env-upsert.XXXXXX")"
  chmod 600 "$tmp_file"

  local updated="false"
  local line key
  while IFS= read -r line || [[ -n "$line" ]]; do
    line="${line%$'\r'}"
    if [[ "$line" != \#* && "$line" == *=* ]]; then
      key="$(trim_whitespace "${line%%=*}")"
      if [[ "$key" == "$target_key" ]]; then
        printf '%s=%s\n' "$target_key" "$new_value" >> "$tmp_file"
        updated="true"
        continue
      fi
    fi
    printf '%s\n' "$line" >> "$tmp_file"
  done < "$env_path"

  if [[ "$updated" == "false" ]]; then
    printf '%s=%s\n' "$target_key" "$new_value" >> "$tmp_file"
  fi

  mv "$tmp_file" "$env_path"
  chmod 600 "$env_path"
}

validate_env_file() {
  local env_path="$1"
  [[ -f "$env_path" ]] || die "Environment file not found: ${env_path}"

  local errors=0
  local app_env tz household_slug dev_auth_bypass
  local postgres_db postgres_user postgres_password database_url
  local api_base_path mcp_mount_path next_public_base_url next_public_base_path next_public_default_locale backend_port
  local otel_protocol docker_network app_encryption_key
  local ha_webhook_secret ha_callback_enabled ha_api_token

  app_env="$(read_env_value "$env_path" "APP_ENV")"
  app_env="${app_env:-development}"
  tz="$(read_env_value "$env_path" "TZ")"
  tz="${tz:-Europe/Berlin}"
  household_slug="$(read_env_value "$env_path" "HOUSEHOLD_SLUG")"
  dev_auth_bypass="$(read_env_value "$env_path" "DEV_AUTH_BYPASS")"
  dev_auth_bypass="${dev_auth_bypass:-false}"

  postgres_db="$(read_env_value "$env_path" "POSTGRES_DB")"
  postgres_user="$(read_env_value "$env_path" "POSTGRES_USER")"
  postgres_password="$(read_env_value "$env_path" "POSTGRES_PASSWORD")"
  database_url="$(read_env_value "$env_path" "DATABASE_URL")"

  api_base_path="$(read_env_value "$env_path" "API_BASE_PATH")"
  api_base_path="${api_base_path:-/api}"
  mcp_mount_path="$(read_env_value "$env_path" "MCP_MOUNT_PATH")"
  mcp_mount_path="${mcp_mount_path:-/mcp}"
  backend_port="$(read_env_value "$env_path" "BACKEND_PORT")"
  backend_port="${backend_port:-8000}"
  next_public_base_url="$(read_env_value "$env_path" "NEXT_PUBLIC_BASE_URL")"
  next_public_base_path="$(read_env_value "$env_path" "NEXT_PUBLIC_BASE_PATH")"
  next_public_default_locale="$(read_env_value "$env_path" "NEXT_PUBLIC_DEFAULT_LOCALE")"
  next_public_default_locale="${next_public_default_locale:-de}"

  otel_protocol="$(read_env_value "$env_path" "OTEL_EXPORTER_OTLP_PROTOCOL")"
  otel_protocol="${otel_protocol:-http/protobuf}"
  docker_network="$(read_env_value "$env_path" "DOCKER_NETWORK")"
  docker_network="${docker_network:-alfheim_task_net}"

  ha_webhook_secret="$(read_env_value "$env_path" "HA_WEBHOOK_SECRET")"
  ha_callback_enabled="$(read_env_value "$env_path" "HA_CALLBACK_ENABLED")"
  ha_callback_enabled="${ha_callback_enabled:-false}"
  ha_api_token="$(read_env_value "$env_path" "HA_API_TOKEN")"
  app_encryption_key="$(read_env_value "$env_path" "APP_ENCRYPTION_KEY")"

  case "$app_env" in
    development|test|production) ;;
    *)
      log_error "APP_ENV must be one of development, test, production (got '${app_env}')."
      errors=$((errors + 1))
      ;;
  esac

  if [[ ! "$household_slug" =~ ^[a-z0-9][a-z0-9_-]*$ ]]; then
    log_error "HOUSEHOLD_SLUG must match ^[a-z0-9][a-z0-9_-]*$ (got '${household_slug}')."
    errors=$((errors + 1))
  fi

  if [[ -z "$tz" ]]; then
    log_error "TZ must not be blank."
    errors=$((errors + 1))
  elif [[ -d /usr/share/zoneinfo && ! -f "/usr/share/zoneinfo/${tz}" ]]; then
    log_error "TZ '${tz}' is not a valid IANA timezone in /usr/share/zoneinfo."
    errors=$((errors + 1))
  fi

  if [[ -z "$postgres_db" || -z "$postgres_user" ]]; then
    log_error "POSTGRES_DB and POSTGRES_USER must not be blank."
    errors=$((errors + 1))
  fi

  if [[ "$database_url" != postgresql+psycopg://* ]]; then
    log_error "DATABASE_URL must use the async psycopg v3 dialect ('postgresql+psycopg://...')."
    errors=$((errors + 1))
  fi

  local norm_api norm_mcp
  norm_api="$(normalize_mount_path "$api_base_path")"
  norm_mcp="$(normalize_mount_path "$mcp_mount_path")"
  if [[ -z "$norm_api" || -z "$norm_mcp" ]]; then
    log_error "API_BASE_PATH and MCP_MOUNT_PATH must not be blank."
    errors=$((errors + 1))
  elif [[ "$norm_api" == "$norm_mcp" ]]; then
    log_error "API_BASE_PATH and MCP_MOUNT_PATH must not be identical ('${norm_api}')."
    errors=$((errors + 1))
  fi

  if ! is_positive_int "$backend_port" || (( backend_port < 1 || backend_port > 65535 )); then
    log_error "BACKEND_PORT must be an integer between 1 and 65535 (got '${backend_port}')."
    errors=$((errors + 1))
  fi

  if [[ -n "$next_public_base_path" && ! "$next_public_base_path" =~ ^/[A-Za-z0-9._/-]*$ ]]; then
    log_error "NEXT_PUBLIC_BASE_PATH must be empty or a clean slash-prefixed path (got '${next_public_base_path}')."
    errors=$((errors + 1))
  fi

  if [[ ! "$next_public_base_url" =~ ^https?://[^[:space:]]+$ ]]; then
    log_error "NEXT_PUBLIC_BASE_URL must be a valid http(s) URL (got '${next_public_base_url}')."
    errors=$((errors + 1))
  fi

  case "$next_public_default_locale" in
    de|en) ;;
    *)
      log_error "NEXT_PUBLIC_DEFAULT_LOCALE must be 'de' or 'en' (got '${next_public_default_locale}')."
      errors=$((errors + 1))
      ;;
  esac

  local lowered_proto
  lowered_proto="$(printf '%s' "$otel_protocol" | tr '[:upper:]' '[:lower:]')"
  if [[ "$lowered_proto" != "http/protobuf" ]]; then
    log_error "OTEL_EXPORTER_OTLP_PROTOCOL must be 'http/protobuf' (got '${otel_protocol}')."
    errors=$((errors + 1))
  fi

  if [[ "$docker_network" != "alfheim_task_net" ]]; then
    log_error "DOCKER_NETWORK must remain 'alfheim_task_net' to preserve default network isolation (got '${docker_network}')."
    errors=$((errors + 1))
  fi

  if [[ "$app_env" == "production" ]]; then
    if is_truthy "$dev_auth_bypass"; then
      log_error "DEV_AUTH_BYPASS=true is forbidden when APP_ENV=production."
      errors=$((errors + 1))
    fi

    if is_placeholder_secret "$postgres_password"; then
      log_error "POSTGRES_PASSWORD must be set to a non-placeholder secret when APP_ENV=production."
      errors=$((errors + 1))
    fi

    local lowered_db_url
    lowered_db_url="$(printf '%s' "$database_url" | tr '[:upper:]' '[:lower:]')"
    if [[ "$lowered_db_url" == *":change-me@"* || "$lowered_db_url" == *":@"* ]]; then
      log_error "DATABASE_URL must not contain a blank or 'change-me' password when APP_ENV=production."
      errors=$((errors + 1))
    fi

    if is_literal_placeholder "$ha_webhook_secret"; then
      log_error "HA_WEBHOOK_SECRET must not be set to the placeholder 'change-me' when APP_ENV=production."
      errors=$((errors + 1))
    fi

    if is_literal_placeholder "$ha_api_token"; then
      log_error "HA_API_TOKEN must not be set to the placeholder 'change-me' when APP_ENV=production."
      errors=$((errors + 1))
    elif is_truthy "$ha_callback_enabled" && is_placeholder_secret "$ha_api_token"; then
      log_error "HA_API_TOKEN must be set to a non-placeholder token when HA_CALLBACK_ENABLED=true and APP_ENV=production."
      errors=$((errors + 1))
    fi

    if is_literal_placeholder "$app_encryption_key"; then
      log_error "APP_ENCRYPTION_KEY must not be set to the placeholder 'change-me' when APP_ENV=production."
      errors=$((errors + 1))
    elif [[ -n "$app_encryption_key" && ${#app_encryption_key} -lt 32 ]]; then
      log_error "APP_ENCRYPTION_KEY must be at least 32 characters when set."
      errors=$((errors + 1))
    fi
  fi

  if (( errors > 0 )); then
    return 1
  fi
  return 0
}

validate_compose_isolation() {
  local compose_path="$1"
  [[ -f "$compose_path" ]] || die "Compose file not found: ${compose_path}"

  if grep -Eq '^[[:space:]]+ports:[[:space:]]*($|\[)' "$compose_path"; then
    die "Refusing deployment: ${compose_path} declares host port mappings, violating zero-host-port isolation."
  fi

  if ! grep -Eq 'alfheim_task_net' "$compose_path"; then
    die "Refusing deployment: ${compose_path} does not reference the isolated 'alfheim_task_net' network."
  fi
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --ctid)
        [[ $# -ge 2 ]] || die "--ctid requires a value."
        CTID="$2"
        shift 2
        ;;
      --hostname)
        [[ $# -ge 2 ]] || die "--hostname requires a value."
        CT_HOSTNAME="$2"
        shift 2
        ;;
      --cores)
        [[ $# -ge 2 ]] || die "--cores requires a value."
        CORES="$2"
        shift 2
        ;;
      --memory)
        [[ $# -ge 2 ]] || die "--memory requires a value."
        MEMORY_MB="$2"
        shift 2
        ;;
      --disk)
        [[ $# -ge 2 ]] || die "--disk requires a value."
        DISK_GB="$2"
        shift 2
        ;;
      --storage)
        [[ $# -ge 2 ]] || die "--storage requires a value."
        STORAGE="$2"
        shift 2
        ;;
      --template-storage)
        [[ $# -ge 2 ]] || die "--template-storage requires a value."
        TEMPLATE_STORAGE="$2"
        shift 2
        ;;
      --bridge)
        [[ $# -ge 2 ]] || die "--bridge requires a value."
        BRIDGE="$2"
        shift 2
        ;;
      --vlan)
        [[ $# -ge 2 ]] || die "--vlan requires a value."
        VLAN_TAG="$2"
        shift 2
        ;;
      --ip-mode)
        [[ $# -ge 2 ]] || die "--ip-mode requires 'dhcp' or 'static'."
        IP_MODE="$(printf '%s' "$2" | tr '[:upper:]' '[:lower:]')"
        IP_MODE_EXPLICIT="true"
        shift 2
        ;;
      --ip)
        [[ $# -ge 2 ]] || die "--ip requires an IPv4 CIDR (e.g. 192.168.10.50/24)."
        STATIC_IP="$2"
        shift 2
        ;;
      --gateway)
        [[ $# -ge 2 ]] || die "--gateway requires an IPv4 address (e.g. 192.168.10.1)."
        GATEWAY="$2"
        shift 2
        ;;
      --dns)
        [[ $# -ge 2 ]] || die "--dns requires one or more DNS server IP addresses."
        DNS_SERVERS="$2"
        shift 2
        ;;
      --install-dir)
        [[ $# -ge 2 ]] || die "--install-dir requires a path."
        INSTALL_DIR="$2"
        shift 2
        ;;
      --ref)
        [[ $# -ge 2 ]] || die "--ref requires a Git branch or tag."
        REPO_REF="$2"
        REPO_REF_EXPLICIT="true"
        shift 2
        ;;
      --image-tag)
        [[ $# -ge 2 ]] || die "--image-tag requires an image tag."
        IMAGE_TAG="$2"
        shift 2
        ;;
      --build-local)
        BUILD_LOCAL="true"
        shift
        ;;
      --ghcr-user)
        [[ $# -ge 2 ]] || die "--ghcr-user requires a username."
        GHCR_USER="$2"
        shift 2
        ;;
      --ghcr-token-env)
        [[ $# -ge 2 ]] || die "--ghcr-token-env requires an environment variable name."
        GHCR_TOKEN_ENV="$2"
        shift 2
        ;;
      --env-file)
        [[ $# -ge 2 ]] || die "--env-file requires a file path."
        ENV_FILE_INPUT="$2"
        shift 2
        ;;
      --write-env)
        [[ $# -ge 2 ]] || die "--write-env requires a file path."
        WRITE_ENV_PATH="$2"
        shift 2
        ;;
      --validate-env)
        [[ $# -ge 2 ]] || die "--validate-env requires a file path."
        VALIDATE_ENV_ONLY="$2"
        shift 2
        ;;
      --non-interactive)
        NON_INTERACTIVE="true"
        shift
        ;;
      --dry-run)
        DRY_RUN="true"
        shift
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        die "Unknown option: $1 (run with --help for usage)."
        ;;
    esac
  done
}

resolve_network_config() {
  if [[ -n "$IP_MODE" ]]; then
    case "$IP_MODE" in
      dhcp|static) ;;
      *) die "Invalid --ip-mode '${IP_MODE}'. Expected 'dhcp' or 'static'." ;;
    esac
  fi

  if [[ "$IP_MODE" == "dhcp" && ( -n "$STATIC_IP" || -n "$GATEWAY" ) ]]; then
    die "Conflicting network flags: --ip/--gateway cannot be combined with --ip-mode dhcp."
  fi

  if [[ -z "$IP_MODE" ]]; then
    if [[ -n "$STATIC_IP" || -n "$GATEWAY" ]]; then
      IP_MODE="static"
    elif can_prompt; then
      local chosen=""
      while true; do
        chosen="$(prompt_value "IP configuration mode (dhcp/static)" "dhcp")"
        chosen="$(printf '%s' "$chosen" | tr '[:upper:]' '[:lower:]')"
        if [[ "$chosen" == "dhcp" || "$chosen" == "static" ]]; then
          IP_MODE="$chosen"
          break
        fi
        printf 'Please enter dhcp or static.\n' >/dev/tty
      done
    else
      IP_MODE="dhcp"
    fi
  fi

  if [[ "$IP_MODE" == "static" ]]; then
    if [[ -z "$STATIC_IP" ]]; then
      if can_prompt; then
        while true; do
          STATIC_IP="$(prompt_value "Static IPv4 address in CIDR format (e.g. 192.168.10.50/24)" "")"
          if validate_ipv4_cidr "$STATIC_IP"; then
            break
          fi
          printf 'Invalid IPv4 CIDR. Example: 192.168.10.50/24\n' >/dev/tty
        done
      else
        die "Static IP mode requires --ip <CIDR> (e.g. --ip 192.168.10.50/24)."
      fi
    elif ! validate_ipv4_cidr "$STATIC_IP"; then
      die "Invalid static IPv4 CIDR '${STATIC_IP}'. Expected format: A.B.C.D/PREFIX (1-32)."
    fi

    if [[ -z "$GATEWAY" ]]; then
      if can_prompt; then
        while true; do
          GATEWAY="$(prompt_value "IPv4 gateway (e.g. 192.168.10.1)" "")"
          if validate_ipv4 "$GATEWAY"; then
            break
          fi
          printf 'Invalid IPv4 gateway address. Example: 192.168.10.1\n' >/dev/tty
        done
      else
        die "Static IP mode requires --gateway <IP> (e.g. --gateway 192.168.10.1)."
      fi
    elif ! validate_ipv4 "$GATEWAY"; then
      die "Invalid IPv4 gateway '${GATEWAY}'."
    fi

    if [[ -z "$DNS_SERVERS" && "$IP_MODE_EXPLICIT" == "false" ]] && can_prompt; then
      DNS_SERVERS="$(prompt_value "Optional DNS server(s) (leave blank to inherit Proxmox host DNS)" "")"
    fi
  fi

  if [[ -n "$DNS_SERVERS" ]]; then
    local -a dns_entries=()
    local dns_entry
    read -r -a dns_entries <<< "$DNS_SERVERS"
    for dns_entry in "${dns_entries[@]}"; do
      if ! validate_ipv4 "$dns_entry"; then
        die "Invalid DNS server IPv4 address '${dns_entry}'."
      fi
    done
  fi

  if [[ -n "$VLAN_TAG" ]]; then
    if ! is_positive_int "$VLAN_TAG" || (( VLAN_TAG < 1 || VLAN_TAG > 4094 )); then
      die "Invalid --vlan '${VLAN_TAG}'. Expected an integer between 1 and 4094."
    fi
  fi

  NET0_SPEC="name=eth0,bridge=${BRIDGE}"
  if [[ "$IP_MODE" == "static" ]]; then
    NET0_SPEC="${NET0_SPEC},ip=${STATIC_IP},gw=${GATEWAY}"
  else
    NET0_SPEC="${NET0_SPEC},ip=dhcp"
  fi
  if [[ -n "$VLAN_TAG" ]]; then
    NET0_SPEC="${NET0_SPEC},tag=${VLAN_TAG}"
  fi
}

validate_lxc_params() {
  if ! validate_hostname "$CT_HOSTNAME"; then
    die "Invalid --hostname '${CT_HOSTNAME}'. Use RFC 1123 hostname characters (letters, digits, hyphens)."
  fi
  if [[ -n "$CTID" ]]; then
    if ! is_positive_int "$CTID" || (( CTID < 100 )); then
      die "Invalid --ctid '${CTID}'. Proxmox CTIDs must be integers >= 100."
    fi
  fi
  is_positive_int "$CORES" || die "Invalid --cores '${CORES}'."
  if ! is_positive_int "$MEMORY_MB" || (( MEMORY_MB < 512 )); then
    die "Invalid --memory '${MEMORY_MB}'. Minimum recommended memory is 512 MiB."
  fi
  if ! is_positive_int "$DISK_GB" || (( DISK_GB < 8 )); then
    die "Invalid --disk '${DISK_GB}'. Minimum recommended rootfs size is 8 GiB."
  fi
  if [[ "$INSTALL_DIR" != /* ]]; then
    die "--install-dir must be an absolute path (got '${INSTALL_DIR}')."
  fi
  if [[ -n "$GHCR_TOKEN_ENV" && ! "$GHCR_TOKEN_ENV" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
    die "Invalid --ghcr-token-env variable name '${GHCR_TOKEN_ENV}'."
  fi
}

detect_local_repo_root() {
  # Guard BASH_SOURCE[0] for `curl ... | bash` where the script is read from stdin.
  local source_path="${BASH_SOURCE[0]:-}"
  if [[ -z "$source_path" || ! -f "$source_path" ]]; then
    return 1
  fi
  local script_dir repo_root
  script_dir="$(cd "$(dirname "$source_path")" && pwd)"
  repo_root="$(cd "${script_dir}/.." && pwd)"
  if [[ -f "${repo_root}/compose.yaml" && -f "${repo_root}/.env.example" ]]; then
    printf '%s' "$repo_root"
    return 0
  fi
  return 1
}

fetch_deployment_templates() {
  local out_dir="$1"
  local local_root=""

  if [[ "$REPO_REF_EXPLICIT" == "false" ]] && local_root="$(detect_local_repo_root)"; then
    log_info "Using compose.yaml and .env.example from local checkout: ${local_root}"
    cp "${local_root}/compose.yaml" "${out_dir}/compose.yaml"
    cp "${local_root}/.env.example" "${out_dir}/.env.example"
    return 0
  fi

  command -v curl >/dev/null 2>&1 || die "curl is required to fetch compose.yaml and .env.example from GitHub."
  local raw_base="https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/${REPO_REF}"
  log_info "Fetching compose.yaml and .env.example from ${raw_base}"
  curl -fsSL "${raw_base}/compose.yaml" -o "${out_dir}/compose.yaml"
  curl -fsSL "${raw_base}/.env.example" -o "${out_dir}/.env.example"
}

prepare_env_file() {
  local template_env="$1"
  local target_env="$2"

  if [[ -n "$ENV_FILE_INPUT" ]]; then
    [[ -f "$ENV_FILE_INPUT" ]] || die "Provided --env-file does not exist: ${ENV_FILE_INPUT}"
    cp "$ENV_FILE_INPUT" "$target_env"
    chmod 600 "$target_env"
    validate_env_file "$target_env" || die "Validation failed for ${ENV_FILE_INPUT}."
    local provided_base_path
    provided_base_path="$(read_env_value "$target_env" "NEXT_PUBLIC_BASE_PATH")"
    if [[ -n "$provided_base_path" && "$BUILD_LOCAL" == "false" ]]; then
      log_warn "NEXT_PUBLIC_BASE_PATH='${provided_base_path}' is baked at Next.js build time; enabling --build-local so the frontend image matches your subpath."
      BUILD_LOCAL="true"
    fi
    return 0
  fi

  cp "$template_env" "$target_env"
  chmod 600 "$target_env"

  local app_env="production"
  local tz household_slug base_url base_path default_locale
  local postgres_db postgres_user postgres_password database_url app_encryption_key
  local ha_base_url ha_webhook_secret ha_callback_enabled ha_api_token
  local otel_enabled otel_endpoint

  tz="$(read_env_value "$template_env" "TZ")"
  tz="${tz:-Europe/Berlin}"
  household_slug="$(read_env_value "$template_env" "HOUSEHOLD_SLUG")"
  household_slug="${household_slug:-dobby}"
  base_url="$(read_env_value "$template_env" "NEXT_PUBLIC_BASE_URL")"
  base_url="${base_url:-https://tasks.local}"
  base_path="$(read_env_value "$template_env" "NEXT_PUBLIC_BASE_PATH")"
  default_locale="$(read_env_value "$template_env" "NEXT_PUBLIC_DEFAULT_LOCALE")"
  default_locale="${default_locale:-de}"
  postgres_db="$(read_env_value "$template_env" "POSTGRES_DB")"
  postgres_db="${postgres_db:-alfheim_task}"
  postgres_user="$(read_env_value "$template_env" "POSTGRES_USER")"
  postgres_user="${postgres_user:-alfheim_task}"
  ha_base_url="$(read_env_value "$template_env" "HA_BASE_URL")"
  ha_base_url="${ha_base_url:-http://homeassistant.local:8123}"
  otel_enabled="false"
  otel_endpoint="$(read_env_value "$template_env" "OTEL_EXPORTER_OTLP_ENDPOINT")"
  otel_endpoint="${otel_endpoint:-http://otel-collector:4318}"
  ha_callback_enabled="false"
  ha_api_token=""
  ha_webhook_secret=""

  # Auto-generate strong server-side secrets; interactive advanced mode may override Postgres password.
  postgres_password="$(generate_secret 24)"
  app_encryption_key="$(generate_secret 32)"

  if can_prompt; then
    printf '\n--- AlfheimTask Quick Setup (all settings can be changed later) ---\n' >/dev/tty
    household_slug="$(prompt_value "HOUSEHOLD_SLUG (lowercase household identifier)" "$household_slug")"
    base_url="$(prompt_value "NEXT_PUBLIC_BASE_URL (LAN/VPN HTTPS reverse-proxy origin)" "$base_url")"
    tz="$(prompt_value "TZ (IANA timezone for chore recurrence)" "$tz")"
    default_locale="$(prompt_value "NEXT_PUBLIC_DEFAULT_LOCALE (de/en)" "$default_locale")"

    if prompt_yes_no "Customize advanced settings (subpath, PostgreSQL names, OpenTelemetry)?" "n"; then
      base_path="$(prompt_value "NEXT_PUBLIC_BASE_PATH (leave blank for dedicated subdomain)" "$base_path")"
      postgres_db="$(prompt_value "POSTGRES_DB" "$postgres_db")"
      postgres_user="$(prompt_value "POSTGRES_USER" "$postgres_user")"
      postgres_password="$(prompt_secret "POSTGRES_PASSWORD" "true")"
      if prompt_yes_no "Enable OpenTelemetry OTLP push export?" "n"; then
        otel_enabled="true"
        otel_endpoint="$(prompt_value "OTEL_EXPORTER_OTLP_ENDPOINT" "$otel_endpoint")"
      fi
    fi

    printf 'Note: Home Assistant integration can be configured securely later in the UI (Automations page) or %s/.env.\n' "$INSTALL_DIR" >/dev/tty
  fi

  database_url="postgresql+psycopg://${postgres_user}:${postgres_password}@postgres:5432/${postgres_db}"

  upsert_env_value "$target_env" "APP_ENV" "$app_env"
  upsert_env_value "$target_env" "TZ" "$tz"
  upsert_env_value "$target_env" "DOCKER_NETWORK" "alfheim_task_net"
  upsert_env_value "$target_env" "BACKEND_IMAGE" "${DEFAULT_BACKEND_REPO}:${IMAGE_TAG}"
  upsert_env_value "$target_env" "FRONTEND_IMAGE" "${DEFAULT_FRONTEND_REPO}:${IMAGE_TAG}"
  upsert_env_value "$target_env" "HOUSEHOLD_SLUG" "$household_slug"
  upsert_env_value "$target_env" "DEV_AUTH_BYPASS" "false"
  upsert_env_value "$target_env" "APP_ENCRYPTION_KEY" "$app_encryption_key"
  upsert_env_value "$target_env" "POSTGRES_DB" "$postgres_db"
  upsert_env_value "$target_env" "POSTGRES_USER" "$postgres_user"
  upsert_env_value "$target_env" "POSTGRES_PASSWORD" "$postgres_password"
  upsert_env_value "$target_env" "DATABASE_URL" "$database_url"
  upsert_env_value "$target_env" "NEXT_PUBLIC_BASE_URL" "$base_url"
  upsert_env_value "$target_env" "NEXT_PUBLIC_BASE_PATH" "$base_path"
  upsert_env_value "$target_env" "NEXT_PUBLIC_DEFAULT_LOCALE" "$default_locale"
  upsert_env_value "$target_env" "OTEL_ENABLED" "$otel_enabled"
  upsert_env_value "$target_env" "OTEL_EXPORTER_OTLP_ENDPOINT" "$otel_endpoint"
  upsert_env_value "$target_env" "HA_BASE_URL" "$ha_base_url"
  upsert_env_value "$target_env" "HA_WEBHOOK_SECRET" "$ha_webhook_secret"
  upsert_env_value "$target_env" "HA_CALLBACK_ENABLED" "$ha_callback_enabled"
  upsert_env_value "$target_env" "HA_API_TOKEN" "$ha_api_token"

  chmod 600 "$target_env"

  if [[ -n "$base_path" && "$BUILD_LOCAL" == "false" ]]; then
    log_warn "NEXT_PUBLIC_BASE_PATH='${base_path}' is baked at Next.js build time; enabling --build-local so the frontend image matches your subpath."
    BUILD_LOCAL="true"
  fi

  validate_env_file "$target_env" || die "Generated .env failed validation. Review the errors above."
}

ensure_proxmox_host() {
  if [[ "$EUID" -ne 0 ]]; then
    die "Run this installer as root on the Proxmox VE host (or use --dry-run to preview)."
  fi
  local cmd
  for cmd in pct pvesm pveam pvesh curl; do
    command -v "$cmd" >/dev/null 2>&1 || die "Required Proxmox host tool '${cmd}' not found."
  done
}

resolve_proxmox_defaults() {
  if [[ "$DRY_RUN" == "true" ]]; then
    CTID="${CTID:-<next-free-ctid>}"
    STORAGE="${STORAGE:-local-lvm}"
    return 0
  fi

  if [[ -z "$CTID" ]]; then
    CTID="$(pvesh get /cluster/nextid)"
    log_info "Selected next available CTID: ${CTID}"
  elif pct status "$CTID" >/dev/null 2>&1; then
    die "Container CTID ${CTID} already exists."
  fi

  if [[ -z "$STORAGE" ]]; then
    STORAGE="$(pvesm status -content rootdir | awk 'NR>1 && $3=="active" {print $1; exit}')"
    [[ -n "$STORAGE" ]] || die "Could not auto-detect an active Proxmox storage pool supporting 'rootdir'. Pass --storage <pool>."
    log_info "Selected container rootfs storage pool: ${STORAGE}"
  fi
}

validate_template_volid() {
  local volid="${1:-}"
  [[ "$volid" != *$'\n'* ]] \
    && (( ${#volid} <= 255 )) \
    && [[ "$volid" =~ ^[^[:space:]]+:vztmpl/debian-12-standard_[^[:space:]]+\.tar\.zst$ ]]
}

ensure_debian12_template() {
  # Reuse an already-downloaded local Debian 12 template first to avoid unnecessary network calls.
  local local_volid=""
  local_volid="$(
    pveam list "$TEMPLATE_STORAGE" 2>/dev/null \
      | awk '{print $1}' \
      | grep -E '(^|:vztmpl/)debian-12-standard_.*_amd64\.tar\.zst$' \
      | sort -V \
      | tail -n 1 \
      || true
  )"
  if [[ -n "$local_volid" ]]; then
    if [[ "$local_volid" != *:vztmpl/* ]]; then
      local_volid="${TEMPLATE_STORAGE}:vztmpl/${local_volid}"
    fi
    log_info "Reusing local LXC template: ${local_volid}"
    printf '%s' "$local_volid"
    return 0
  fi

  log_info "Updating Proxmox appliance template catalog..."
  pveam update >&2
  local template_name
  template_name="$(
    pveam available -section system \
      | awk '/debian-12-standard_.*_amd64\.tar\.zst/ {print $2}' \
      | sort -V \
      | tail -n 1
  )"
  [[ -n "$template_name" ]] || die "Unable to find a Debian 12 standard LXC template via pveam."

  log_info "Downloading LXC template ${template_name} into ${TEMPLATE_STORAGE}..."
  pveam download "$TEMPLATE_STORAGE" "$template_name" >&2

  printf '%s:vztmpl/%s' "$TEMPLATE_STORAGE" "$template_name"
}

wait_for_lxc_network() {
  local ctid="$1"
  local attempt ip_addr=""
  for (( attempt = 1; attempt <= 30; attempt++ )); do
    ip_addr="$(pct exec "$ctid" -- hostname -I 2>/dev/null | awk '{print $1}' || true)"
    if [[ -n "$ip_addr" ]]; then
      printf '%s' "$ip_addr"
      return 0
    fi
    sleep 2
  done
  die "Timed out waiting for LXC ${ctid} to acquire an IPv4 address after 30 attempts."
}

install_docker_in_lxc() {
  local ctid="$1"
  local need_git="$2"
  log_info "Installing Docker Engine and Docker Compose plugin inside LXC ${ctid}..."
  pct exec "$ctid" -- bash -s -- "$need_git" <<'EOF'
set -Eeuo pipefail
export DEBIAN_FRONTEND=noninteractive
need_git="$1"

apt-get update
apt-get install -y --no-install-recommends ca-certificates curl gnupg
if [[ "$need_git" == "true" ]]; then
  apt-get install -y --no-install-recommends git
fi

install -m 0755 -d /etc/apt/keyrings
if [[ ! -f /etc/apt/keyrings/docker.asc ]]; then
  curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
fi

arch="$(dpkg --print-architecture)"
codename="$(. /etc/os-release && printf '%s' "$VERSION_CODENAME")"
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian %s stable\n' "$arch" "$codename" \
  > /etc/apt/sources.list.d/docker.list

apt-get update
apt-get install -y --no-install-recommends docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
EOF
}

deploy_stack_in_lxc() {
  local ctid="$1"
  local staged_compose="$2"
  local staged_env="$3"

  if [[ "$BUILD_LOCAL" == "true" ]]; then
    log_info "Cloning ${REPO_URL} (ref: ${REPO_REF}) into ${INSTALL_DIR} for local image build..."
    pct exec "$ctid" -- bash -s -- "$REPO_URL" "$REPO_REF" "$INSTALL_DIR" <<'EOF'
set -Eeuo pipefail
repo_url="$1"
repo_ref="$2"
install_dir="$3"

mkdir -p "$(dirname "$install_dir")"
if [[ ! -d "${install_dir}/.git" ]]; then
  git clone --branch "$repo_ref" --depth 1 "$repo_url" "$install_dir"
fi
EOF
  else
    pct exec "$ctid" -- mkdir -p "$INSTALL_DIR"
    pct push "$ctid" "$staged_compose" "${INSTALL_DIR}/compose.yaml" --perms 0644
  fi

  pct push "$ctid" "$staged_env" "${INSTALL_DIR}/.env" --perms 0600

  # Optional GHCR login only when the operator supplies credentials for private packages.
  if [[ -n "$GHCR_USER" || -n "$GHCR_TOKEN_ENV" ]]; then
    local ghcr_token=""
    if [[ -n "$GHCR_TOKEN_ENV" ]]; then
      ghcr_token="${!GHCR_TOKEN_ENV:-}"
      [[ -n "$ghcr_token" ]] || die "Environment variable '${GHCR_TOKEN_ENV}' is empty or unset."
    elif can_prompt; then
      ghcr_token="$(prompt_secret "GHCR Personal Access Token (read:packages)" "false")"
    fi
    [[ -n "$GHCR_USER" ]] || die "--ghcr-user is required when authenticating with GHCR."
    [[ -n "$ghcr_token" ]] || die "GHCR token is required when --ghcr-user is set."
    log_info "Authenticating Docker inside LXC ${ctid} with ghcr.io as ${GHCR_USER}..."
    printf '%s' "$ghcr_token" | pct exec "$ctid" -- docker login ghcr.io -u "$GHCR_USER" --password-stdin
  fi

  log_info "Validating Compose configuration and starting AlfheimTask on alfheim_task_net..."
  pct exec "$ctid" -- bash -s -- "$INSTALL_DIR" "$BUILD_LOCAL" <<'EOF'
set -Eeuo pipefail
install_dir="$1"
build_local="$2"

cd "$install_dir"
chmod 600 .env
docker compose config --quiet

if [[ "$build_local" == "true" ]]; then
  docker compose build
else
  docker compose pull
fi

docker compose up -d
EOF
}

verify_stack_in_lxc() {
  local ctid="$1"
  local staged_env="$2"
  local backend_port base_path
  backend_port="$(read_env_value "$staged_env" "BACKEND_PORT")"
  backend_port="${backend_port:-8000}"
  base_path="$(normalize_mount_path "$(read_env_value "$staged_env" "NEXT_PUBLIC_BASE_PATH")")"
  if [[ "$base_path" == "/" ]]; then
    base_path=""
  fi

  log_info "Verifying internal /health, /ready, and /api/status probes inside alfheim_task_net..."
  pct exec "$ctid" -- bash -s -- "$INSTALL_DIR" "$backend_port" "$base_path" <<'EOF'
set -Eeuo pipefail
install_dir="$1"
backend_port="$2"
base_path="$3"

cd "$install_dir"

health_ok="false"
ready_ok="false"
frontend_ok="false"

for (( attempt = 1; attempt <= 30; attempt++ )); do
  if [[ "$health_ok" == "false" ]]; then
    if health_body="$(docker compose exec -T backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:${backend_port}/health', timeout=3).read().decode())" 2>/dev/null)" \
      && [[ "$health_body" == *'"status":"ok"'* ]]; then
      printf '[OK] backend /health: %s\n' "$health_body"
      health_ok="true"
    fi
  fi

  if [[ "$health_ok" == "true" && "$ready_ok" == "false" ]]; then
    if ready_body="$(docker compose exec -T backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:${backend_port}/ready', timeout=3).read().decode())" 2>/dev/null)" \
      && [[ "$ready_body" == *'"status":"ready"'* && "$ready_body" == *'"database":"ok"'* ]]; then
      printf '[OK] backend /ready: %s\n' "$ready_body"
      ready_ok="true"
    fi
  fi

  if [[ "$ready_ok" == "true" && "$frontend_ok" == "false" ]]; then
    if status_body="$(docker compose exec -T frontend node -e "fetch('http://127.0.0.1:3000${base_path}/api/status').then(r=>r.text()).then(console.log)" 2>/dev/null)" \
      && [[ "$status_body" == *'"databaseReady":true'* ]]; then
      printf '[OK] frontend %s/api/status: %s\n' "$base_path" "$status_body"
      frontend_ok="true"
    fi
  fi

  if [[ "$health_ok" == "true" && "$ready_ok" == "true" && "$frontend_ok" == "true" ]]; then
    docker compose ps
    exit 0
  fi

  sleep 2
done

docker compose ps
docker compose logs --tail=50
exit 1
EOF
}

print_dry_run_plan() {
  local staged_env="$1"
  local app_env household_slug base_url base_path backend_image frontend_image otel_enabled ha_callback_enabled
  app_env="$(read_env_value "$staged_env" "APP_ENV")"
  household_slug="$(read_env_value "$staged_env" "HOUSEHOLD_SLUG")"
  base_url="$(read_env_value "$staged_env" "NEXT_PUBLIC_BASE_URL")"
  base_path="$(read_env_value "$staged_env" "NEXT_PUBLIC_BASE_PATH")"
  backend_image="$(read_env_value "$staged_env" "BACKEND_IMAGE")"
  frontend_image="$(read_env_value "$staged_env" "FRONTEND_IMAGE")"
  otel_enabled="$(read_env_value "$staged_env" "OTEL_ENABLED")"
  ha_callback_enabled="$(read_env_value "$staged_env" "HA_CALLBACK_ENABLED")"

  local build_mode_desc dns_flag=""
  if [[ "$BUILD_LOCAL" == "true" ]]; then
    build_mode_desc="local docker compose build"
  else
    build_mode_desc="GHCR pull (${backend_image}, ${frontend_image})"
  fi
  if [[ -n "$DNS_SERVERS" ]]; then
    dns_flag=" --nameserver \"${DNS_SERVERS}\""
  fi

  cat <<EOF

=== AlfheimTask Proxmox Installer (DRY RUN) ===
CTID:              ${CTID}
Hostname:          ${CT_HOSTNAME}
Resources:         ${CORES} vCPU / ${MEMORY_MB} MiB RAM / ${DISK_GB} GiB rootfs (${STORAGE})
LXC Type:          unprivileged Debian 12 (features: nesting=1,keyctl=1)
Network (net0):    ${NET0_SPEC}
DNS Servers:       ${DNS_SERVERS:-<inherit Proxmox host>}
Install Dir:       ${INSTALL_DIR}
Source Ref:        ${REPO_REF}
Build Mode:        ${build_mode_desc}
APP_ENV:           ${app_env}
HOUSEHOLD_SLUG:    ${household_slug}
BASE_URL:          ${base_url}${base_path}
OTEL_ENABLED:      ${otel_enabled}
HA_CALLBACKS:      ${ha_callback_enabled} (configurable later in UI -> Automations)
Docker Network:    alfheim_task_net (isolated bridge, zero exposed host ports)
Env Permissions:   0600 (validated)

Planned Proxmox LXC command:
  pct create ${CTID} ${TEMPLATE_STORAGE}:vztmpl/debian-12-standard_<latest>_amd64.tar.zst \\
    --hostname ${CT_HOSTNAME} --cores ${CORES} --memory ${MEMORY_MB} --swap 512 \\
    --rootfs ${STORAGE}:${DISK_GB} --net0 ${NET0_SPEC} \\
    --unprivileged 1 --features nesting=1,keyctl=1 --onboot 1 --start 0${dns_flag}

Post-install verification commands (inside LXC ${CTID}):
  cd ${INSTALL_DIR} && docker compose ps
  docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read().decode())"
  docker compose exec backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/ready').read().decode())"
  docker compose exec frontend node -e "fetch('http://127.0.0.1:3000${base_path}/api/status').then(r=>r.text()).then(console.log)"
EOF
}

print_post_install_summary() {
  local ctid="$1"
  local ip_addr="$2"
  local staged_env="$3"
  local household_slug base_url base_path
  household_slug="$(read_env_value "$staged_env" "HOUSEHOLD_SLUG")"
  base_url="$(read_env_value "$staged_env" "NEXT_PUBLIC_BASE_URL")"
  base_path="$(read_env_value "$staged_env" "NEXT_PUBLIC_BASE_PATH")"

  cat <<EOF

====================================================================
AlfheimTask installed and verified inside Proxmox LXC ${ctid}
====================================================================
Hostname:          ${CT_HOSTNAME}
IP Mode:           ${IP_MODE}
Assigned IPv4:     ${ip_addr}
Install Directory: ${INSTALL_DIR} (inside LXC ${ctid})
Household Slug:    ${household_slug}
Configured Origin: ${base_url}${base_path}
Docker Network:    alfheim_task_net (zero host ports exposed)

Manual health & readiness checks (from Proxmox host):
  pct exec ${ctid} -- bash -lc 'cd ${INSTALL_DIR} && docker compose ps'
  pct exec ${ctid} -- bash -lc 'cd ${INSTALL_DIR} && docker compose exec -T backend python -c "import urllib.request; print(urllib.request.urlopen(\"http://127.0.0.1:8000/health\").read().decode())"'
  pct exec ${ctid} -- bash -lc 'cd ${INSTALL_DIR} && docker compose exec -T backend python -c "import urllib.request; print(urllib.request.urlopen(\"http://127.0.0.1:8000/ready\").read().decode())"'

Next Step — Local HTTPS Reverse Proxy (LAN / Tailscale / VPN only):
  1. Attach your local HTTPS reverse proxy (Caddy, Nginx, or Traefik) to Docker network 'alfheim_task_net'.
  2. Strip client-supplied 'X-Forwarded-User' and 'X-Auth-Request-User' headers before injecting the authenticated user identity.
  3. Route UI & BFF traffic to http://frontend:3000, and route /mcp and /api/home-assistant/webhooks/trigger to http://backend:8000.
  4. Configure Home Assistant anytime from the UI (Automations page, stored encrypted) or adjust advanced settings in ${INSTALL_DIR}/.env.
  5. See docs/en/how-to/reverse-proxy.md and docs/en/reference/reverse-proxy-configs.md for ready-to-use snippets.
====================================================================
EOF
}

main() {
  parse_args "$@"

  if [[ -n "$VALIDATE_ENV_ONLY" ]]; then
    validate_env_file "$VALIDATE_ENV_ONLY"
    log_info "Environment file validated cleanly: ${VALIDATE_ENV_ONLY}"
    exit 0
  fi

  TEMP_DIR="$(mktemp -d)"
  chmod 700 "$TEMP_DIR"

  validate_lxc_params
  resolve_network_config

  if [[ "$DRY_RUN" == "false" ]]; then
    ensure_proxmox_host
  fi
  resolve_proxmox_defaults

  fetch_deployment_templates "$TEMP_DIR"
  validate_compose_isolation "${TEMP_DIR}/compose.yaml"

  local staged_env="${TEMP_DIR}/.env"
  prepare_env_file "${TEMP_DIR}/.env.example" "$staged_env"

  if [[ -n "$WRITE_ENV_PATH" ]]; then
    cp "$staged_env" "$WRITE_ENV_PATH"
    chmod 600 "$WRITE_ENV_PATH"
    log_info "Wrote validated .env (0600) to ${WRITE_ENV_PATH}"
  fi

  if [[ "$DRY_RUN" == "true" ]]; then
    print_dry_run_plan "$staged_env"
    exit 0
  fi

  local template_volid
  template_volid="$(ensure_debian12_template)"
  if ! validate_template_volid "$template_volid"; then
    die "Resolved invalid Proxmox LXC template identifier (length=${#template_volid}): ${template_volid}"
  fi

  log_info "Creating unprivileged Debian 12 LXC ${CTID} (${CT_HOSTNAME}, net0=${NET0_SPEC})..."
  local -a pct_args=(
    "$CTID" "$template_volid"
    --hostname "$CT_HOSTNAME"
    --cores "$CORES"
    --memory "$MEMORY_MB"
    --swap 512
    --rootfs "${STORAGE}:${DISK_GB}"
    --net0 "$NET0_SPEC"
    --unprivileged 1
    --features "nesting=1,keyctl=1"
    --onboot 1
    --start 0
  )
  if [[ -n "$DNS_SERVERS" ]]; then
    pct_args+=(--nameserver "$DNS_SERVERS")
  fi
  pct create "${pct_args[@]}"

  log_info "Starting LXC ${CTID}..."
  pct start "$CTID"

  local assigned_ip
  assigned_ip="$(wait_for_lxc_network "$CTID")"
  log_info "LXC ${CTID} online with IPv4 address ${assigned_ip}."

  install_docker_in_lxc "$CTID" "$BUILD_LOCAL"
  deploy_stack_in_lxc "$CTID" "${TEMP_DIR}/compose.yaml" "$staged_env"
  verify_stack_in_lxc "$CTID" "$staged_env"
  print_post_install_summary "$CTID" "$assigned_ip" "$staged_env"
}

if [[ "${ALFHEIM_INSTALLER_SOURCE_ONLY:-false}" != "true" ]]; then
  main "$@"
fi
