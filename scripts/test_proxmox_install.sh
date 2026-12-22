#!/usr/bin/env bash
# Offline verification suite for scripts/proxmox-install.sh (no Proxmox host required).

set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
INSTALLER="${SCRIPT_DIR}/proxmox-install.sh"

TMP_DIR="$(mktemp -d)"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT

TESTS_RUN=0
TESTS_FAILED=0

pass() {
  TESTS_RUN=$((TESTS_RUN + 1))
  printf '[PASS] %s\n' "$1"
}

fail() {
  TESTS_RUN=$((TESTS_RUN + 1))
  TESTS_FAILED=$((TESTS_FAILED + 1))
  printf '[FAIL] %s\n' "$1" >&2
}

assert_success() {
  local label="$1"
  shift
  local output=""
  if output="$("$@" 2>&1)"; then
    pass "$label"
  else
    fail "${label} (unexpected failure: ${output})"
  fi
}

assert_failure() {
  local label="$1"
  local expected_substring="$2"
  shift 2
  local output=""
  if output="$("$@" 2>&1)"; then
    fail "${label} (expected failure, but succeeded)"
  elif [[ "$output" == *"$expected_substring"* ]]; then
    pass "$label"
  else
    fail "${label} (expected error containing '${expected_substring}', got: ${output})"
  fi
}

assert_output_contains() {
  local label="$1"
  local expected_substring="$2"
  shift 2
  local output=""
  if output="$("$@" 2>&1)"; then
    if [[ "$output" == *"$expected_substring"* ]]; then
      pass "$label"
    else
      fail "${label} (missing '${expected_substring}' in output)"
    fi
  else
    fail "${label} (command failed: ${output})"
  fi
}

get_file_mode() {
  local path="$1"
  if stat -f '%Lp' "$path" >/dev/null 2>&1; then
    stat -f '%Lp' "$path"
  else
    stat -c '%a' "$path"
  fi
}

assert_success "bash -n syntax check" bash -n "$INSTALLER"

generated_env="${TMP_DIR}/generated.env"
assert_output_contains \
  "DHCP default resolves net0 to ip=dhcp" \
  "Network (net0):    name=eth0,bridge=vmbr0,ip=dhcp" \
  bash "$INSTALLER" --dry-run --non-interactive --write-env "$generated_env"

if [[ "$(get_file_mode "$generated_env")" == "600" ]]; then
  pass "generated .env enforces 0600 permissions"
else
  fail "generated .env permissions expected 600, got $(get_file_mode "$generated_env")"
fi

assert_success "generated production .env passes --validate-env" \
  bash "$INSTALLER" --validate-env "$generated_env"

if grep -q '^OTEL_ENABLED=false$' "$generated_env" \
  && grep -q '^HA_CALLBACK_ENABLED=false$' "$generated_env" \
  && grep -q '^HA_WEBHOOK_SECRET=$' "$generated_env" \
  && grep -Eq '^APP_ENCRYPTION_KEY=[0-9a-f]{64}$' "$generated_env"; then
  pass "generated .env sets minimal defaults (OTEL/HA off, auto-generated APP_ENCRYPTION_KEY)"
else
  fail "generated .env missing expected minimal defaults or 64-hex APP_ENCRYPTION_KEY"
fi

assert_output_contains \
  "static IP mode sets CIDR, gateway, VLAN, and DNS" \
  "Network (net0):    name=eth0,bridge=vmbr0,ip=192.168.10.50/24,gw=192.168.10.1,tag=20" \
  bash "$INSTALLER" --dry-run --non-interactive --ip-mode static --ip 192.168.10.50/24 --gateway 192.168.10.1 --vlan 20 --dns 192.168.10.1

assert_output_contains \
  "passing --ip infers static mode automatically" \
  "Network (net0):    name=eth0,bridge=vmbr0,ip=10.20.30.40/24,gw=10.20.30.1" \
  bash "$INSTALLER" --dry-run --non-interactive --ip 10.20.30.40/24 --gateway 10.20.30.1

assert_failure \
  "rejects --ip-mode dhcp combined with --ip" \
  "Conflicting network flags" \
  bash "$INSTALLER" --dry-run --non-interactive --ip-mode dhcp --ip 192.168.10.50/24 --gateway 192.168.10.1

assert_failure \
  "rejects static mode without --ip" \
  "Static IP mode requires --ip" \
  bash "$INSTALLER" --dry-run --non-interactive --ip-mode static --gateway 192.168.10.1

assert_failure \
  "rejects static mode without --gateway" \
  "Static IP mode requires --gateway" \
  bash "$INSTALLER" --dry-run --non-interactive --ip-mode static --ip 192.168.10.50/24

assert_failure \
  "rejects malformed IPv4 CIDR (octet > 255)" \
  "Invalid static IPv4 CIDR" \
  bash "$INSTALLER" --dry-run --non-interactive --ip 192.168.300.10/24 --gateway 192.168.10.1

assert_failure \
  "rejects malformed IPv4 CIDR (prefix > 32)" \
  "Invalid static IPv4 CIDR" \
  bash "$INSTALLER" --dry-run --non-interactive --ip 192.168.10.50/33 --gateway 192.168.10.1

assert_failure \
  "rejects malformed IPv4 gateway" \
  "Invalid IPv4 gateway" \
  bash "$INSTALLER" --dry-run --non-interactive --ip 192.168.10.50/24 --gateway 192.168.10.999

make_env_copy() {
  local dest="$1"
  cp "$generated_env" "$dest"
  chmod 600 "$dest"
}

env_bypass="${TMP_DIR}/bypass.env"
make_env_copy "$env_bypass"
sed 's/^DEV_AUTH_BYPASS=.*/DEV_AUTH_BYPASS=true/' "$env_bypass" > "${env_bypass}.tmp" && mv "${env_bypass}.tmp" "$env_bypass"
assert_failure \
  "rejects DEV_AUTH_BYPASS=true when APP_ENV=production" \
  "DEV_AUTH_BYPASS=true is forbidden" \
  bash "$INSTALLER" --validate-env "$env_bypass"

env_pg_placeholder="${TMP_DIR}/pg-placeholder.env"
make_env_copy "$env_pg_placeholder"
sed 's/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=change-me/' "$env_pg_placeholder" > "${env_pg_placeholder}.tmp" && mv "${env_pg_placeholder}.tmp" "$env_pg_placeholder"
assert_failure \
  "rejects placeholder POSTGRES_PASSWORD in production" \
  "POSTGRES_PASSWORD must be set to a non-placeholder secret" \
  bash "$INSTALLER" --validate-env "$env_pg_placeholder"

env_db_placeholder="${TMP_DIR}/db-placeholder.env"
make_env_copy "$env_db_placeholder"
sed 's|^DATABASE_URL=.*|DATABASE_URL=postgresql+psycopg://alfheim_task:change-me@postgres:5432/alfheim_task|' "$env_db_placeholder" > "${env_db_placeholder}.tmp" && mv "${env_db_placeholder}.tmp" "$env_db_placeholder"
assert_failure \
  "rejects placeholder password in DATABASE_URL in production" \
  "DATABASE_URL must not contain a blank or 'change-me' password" \
  bash "$INSTALLER" --validate-env "$env_db_placeholder"

env_db_blank="${TMP_DIR}/db-blank.env"
make_env_copy "$env_db_blank"
sed 's|^DATABASE_URL=.*|DATABASE_URL=postgresql+psycopg://alfheim_task:@postgres:5432/alfheim_task|' "$env_db_blank" > "${env_db_blank}.tmp" && mv "${env_db_blank}.tmp" "$env_db_blank"
assert_failure \
  "rejects blank password in DATABASE_URL in production" \
  "DATABASE_URL must not contain a blank or 'change-me' password" \
  bash "$INSTALLER" --validate-env "$env_db_blank"

env_subpath="${TMP_DIR}/subpath.env"
make_env_copy "$env_subpath"
sed 's|^NEXT_PUBLIC_BASE_PATH=.*|NEXT_PUBLIC_BASE_PATH=/tasks|' "$env_subpath" > "${env_subpath}.tmp" && mv "${env_subpath}.tmp" "$env_subpath"
assert_output_contains \
  "non-empty NEXT_PUBLIC_BASE_PATH in --env-file auto-enables local build" \
  "Build Mode:        local docker compose build" \
  bash "$INSTALLER" --dry-run --non-interactive --env-file "$env_subpath"

env_ha_secret="${TMP_DIR}/ha-secret.env"
make_env_copy "$env_ha_secret"
sed 's/^HA_WEBHOOK_SECRET=.*/HA_WEBHOOK_SECRET=change-me/' "$env_ha_secret" > "${env_ha_secret}.tmp" && mv "${env_ha_secret}.tmp" "$env_ha_secret"
assert_failure \
  "rejects literal placeholder HA_WEBHOOK_SECRET in production" \
  "HA_WEBHOOK_SECRET must not be set to the placeholder 'change-me'" \
  bash "$INSTALLER" --validate-env "$env_ha_secret"

env_short_enc="${TMP_DIR}/short-enc.env"
make_env_copy "$env_short_enc"
sed 's/^APP_ENCRYPTION_KEY=.*/APP_ENCRYPTION_KEY=too-short/' "$env_short_enc" > "${env_short_enc}.tmp" && mv "${env_short_enc}.tmp" "$env_short_enc"
assert_failure \
  "rejects short APP_ENCRYPTION_KEY in production" \
  "APP_ENCRYPTION_KEY must be at least 32 characters" \
  bash "$INSTALLER" --validate-env "$env_short_enc"

env_blank_enc="${TMP_DIR}/blank-enc.env"
make_env_copy "$env_blank_enc"
sed 's/^APP_ENCRYPTION_KEY=.*/APP_ENCRYPTION_KEY=/' "$env_blank_enc" > "${env_blank_enc}.tmp" && mv "${env_blank_enc}.tmp" "$env_blank_enc"
assert_success \
  "allows blank APP_ENCRYPTION_KEY for .env-only production deployments" \
  bash "$INSTALLER" --validate-env "$env_blank_enc"

env_ha_callback="${TMP_DIR}/ha-callback.env"
make_env_copy "$env_ha_callback"
sed -e 's/^HA_CALLBACK_ENABLED=.*/HA_CALLBACK_ENABLED=true/' -e 's/^HA_API_TOKEN=.*/HA_API_TOKEN=change-me/' "$env_ha_callback" > "${env_ha_callback}.tmp" && mv "${env_ha_callback}.tmp" "$env_ha_callback"
assert_failure \
  "rejects placeholder HA_API_TOKEN when HA_CALLBACK_ENABLED=true in production" \
  "HA_API_TOKEN must not be set to the placeholder 'change-me'" \
  bash "$INSTALLER" --validate-env "$env_ha_callback"

env_ha_callback_blank="${TMP_DIR}/ha-callback-blank.env"
make_env_copy "$env_ha_callback_blank"
sed -e 's/^HA_CALLBACK_ENABLED=.*/HA_CALLBACK_ENABLED=true/' -e 's/^HA_API_TOKEN=.*/HA_API_TOKEN=/' "$env_ha_callback_blank" > "${env_ha_callback_blank}.tmp" && mv "${env_ha_callback_blank}.tmp" "$env_ha_callback_blank"
assert_failure \
  "rejects blank HA_API_TOKEN when HA_CALLBACK_ENABLED=true in production" \
  "HA_API_TOKEN must be set to a non-placeholder token" \
  bash "$INSTALLER" --validate-env "$env_ha_callback_blank"

env_bad_network="${TMP_DIR}/bad-network.env"
make_env_copy "$env_bad_network"
sed 's/^DOCKER_NETWORK=.*/DOCKER_NETWORK=other_net/' "$env_bad_network" > "${env_bad_network}.tmp" && mv "${env_bad_network}.tmp" "$env_bad_network"
assert_failure \
  "rejects non-alfheim_task_net DOCKER_NETWORK" \
  "DOCKER_NETWORK must remain 'alfheim_task_net'" \
  bash "$INSTALLER" --validate-env "$env_bad_network"

env_bad_slug="${TMP_DIR}/bad-slug.env"
make_env_copy "$env_bad_slug"
sed 's/^HOUSEHOLD_SLUG=.*/HOUSEHOLD_SLUG=Invalid Slug!/' "$env_bad_slug" > "${env_bad_slug}.tmp" && mv "${env_bad_slug}.tmp" "$env_bad_slug"
assert_failure \
  "rejects invalid HOUSEHOLD_SLUG" \
  "HOUSEHOLD_SLUG must match" \
  bash "$INSTALLER" --validate-env "$env_bad_slug"

assert_output_contains \
  "--build-local switches plan to local docker compose build" \
  "Build Mode:        local docker compose build" \
  bash "$INSTALLER" --dry-run --non-interactive --build-local

run_piped_validate() {
  bash -s -- --validate-env "$1" < "$2"
}

assert_success \
  "supports piped stdin execution (curl | bash pattern)" \
  run_piped_validate "$generated_env" "$INSTALLER"

env_from_example_prod="${TMP_DIR}/example-prod.env"
cp "${REPO_ROOT}/.env.example" "$env_from_example_prod"
sed 's/^APP_ENV=.*/APP_ENV=production/' "$env_from_example_prod" > "${env_from_example_prod}.tmp" && mv "${env_from_example_prod}.tmp" "$env_from_example_prod"
assert_failure \
  "unmodified .env.example switched to production is rejected" \
  "POSTGRES_PASSWORD must be set to a non-placeholder secret" \
  bash "$INSTALLER" --validate-env "$env_from_example_prod"

# Mock-Proxmox tests for ensure_debian12_template() stdout isolation and local-first reuse.
mock_local_bin="${TMP_DIR}/mock-local-bin"
mkdir -p "$mock_local_bin"
cat > "${mock_local_bin}/pveam" <<'EOF'
#!/usr/bin/env bash
case "${1:-}" in
  list)
    printf 'NAME                                                     SIZE\n'
    printf 'local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst    124.21MB\n'
    ;;
  update|download)
    printf 'UNEXPECTED_NETWORK_CALL: %s\n' "$*" >&2
    exit 99
    ;;
  *)
    exit 1
    ;;
esac
EOF
chmod +x "${mock_local_bin}/pveam"

local_stdout=""
local_stderr="${TMP_DIR}/local-template.stderr"
if local_stdout="$(
  PATH="${mock_local_bin}:${PATH}" \
  ALFHEIM_INSTALLER_SOURCE_ONLY=true \
  bash -c 'source "$1"; ensure_debian12_template' _ "$INSTALLER" 2>"$local_stderr"
)"; then
  if [[ "$local_stdout" == "local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst" ]] \
    && (( ${#local_stdout} <= 255 )) \
    && grep -q 'Reusing local LXC template' "$local_stderr"; then
    pass "ensure_debian12_template reuses local template cleanly without stdout pollution"
  else
    fail "ensure_debian12_template local hit returned unexpected stdout='${local_stdout}'"
  fi
else
  fail "ensure_debian12_template local hit failed unexpectedly: $(cat "$local_stderr")"
fi

mock_remote_bin="${TMP_DIR}/mock-remote-bin"
mkdir -p "$mock_remote_bin"
cat > "${mock_remote_bin}/pveam" <<'EOF'
#!/usr/bin/env bash
case "${1:-}" in
  list)
    printf 'NAME SIZE\n'
    ;;
  update)
    printf 'update successful: fetched 400+ characters of catalog metadata %0300d\n' 0
    ;;
  available)
    printf 'system debian-12-standard_12.11-1_amd64.tar.zst\n'
    printf 'system debian-12-standard_12.12-1_amd64.tar.zst\n'
    ;;
  download)
    printf 'downloading http://download.proxmox.com/images/system/%s\n' "$3"
    printf 'progress: %0300d\n' 100
    printf 'download finished\n'
    ;;
  *)
    exit 1
    ;;
esac
EOF
chmod +x "${mock_remote_bin}/pveam"

remote_stdout=""
remote_stderr="${TMP_DIR}/remote-template.stderr"
if remote_stdout="$(
  PATH="${mock_remote_bin}:${PATH}" \
  ALFHEIM_INSTALLER_SOURCE_ONLY=true \
  bash -c 'source "$1"; ensure_debian12_template' _ "$INSTALLER" 2>"$remote_stderr"
)"; then
  if [[ "$remote_stdout" == "local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst" ]] \
    && (( ${#remote_stdout} <= 255 )) \
    && grep -q 'download finished' "$remote_stderr"; then
    pass "ensure_debian12_template routes noisy pveam download output to stderr and returns clean volid"
  else
    fail "ensure_debian12_template remote download leaked stdout='${remote_stdout}'"
  fi
else
  fail "ensure_debian12_template remote download failed unexpectedly: $(cat "$remote_stderr")"
fi

printf '\nSummary: %d tests run, %d failed.\n' "$TESTS_RUN" "$TESTS_FAILED"
if (( TESTS_FAILED > 0 )); then
  exit 1
fi
