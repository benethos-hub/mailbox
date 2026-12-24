#!/bin/sh
# Makes the demo with the connector anew: Stalwart with the mailboxes
# anna and ben of invented mail, the mailbox service on PostgreSQL with
# an administrator, Ory Hydra with a PostgreSQL of its own, the MCP
# server in the program oauth, and Caddy as the one door on
# 127.0.0.1:37443. It shows that no mail leaves the mail server, and
# removes the setup if one could. Last it checks itself through Caddy.
#
# Needs Docker with compose, curl and a POSIX shell: on Linux, in WSL,
# or in Git Bash with Docker Desktop. The public address is the https
# address a proxy that ends TLS forwards to 127.0.0.1:37443 (README.md):
#   MAILBOX_DEMO_PUBLIC_URL=https://connector.example \
#       sh containers/demo/mailbox-service-with-mcp-connector/setup.sh
#
# It runs the release of the service this checkout names.
# MAILBOX_VERSION names another, MAILBOX_DEMO_SERVICE=local builds the
# images from the checkout instead. MAILBOX_DEMO_FILES=1 adds mails with
# files of 1 to 20 MiB, MAILBOX_MCP_RIGHTS_SECONDS names another time a
# caller's rights count than 60 seconds. It removes an earlier run first.
# What it makes stays in secrets/ beside it, never versioned. down.sh
# removes it all.

set -eu
umask 077
# Git Bash would turn /env/demo.py into a Windows path.
export MSYS_NO_PATHCONV=1

say() { printf 'setup: %s\n' "$1" >&2; }
# Runs quietly, and shows the end of what it said when it fails.
quiet() {
    out=$("$@" 2>&1) || { printf '%s\n' "$out" | tail -n 20 >&2; return 1; }
}

# The folder as Docker on this system reads it: Git Bash has pwd -W.
cd "$(dirname "$0")"
here=$(pwd -W 2>/dev/null || pwd)
root="$here/../../.."
cd "$here"
compose="docker compose"
all="--profile tools"
door="http://127.0.0.1:37443"

public=${MAILBOX_DEMO_PUBLIC_URL:-}
if [ -z "$public" ]; then
    say "MAILBOX_DEMO_PUBLIC_URL is missing: the https address a proxy forwards to 127.0.0.1:37443"
    say "README.md beside this script says what it needs"
    exit 1
fi
public=${public%/}
host=${public#https://}
case "$public" in
    https://*) ;;
    *) say "MAILBOX_DEMO_PUBLIC_URL is an https address"; exit 1 ;;
esac
case "$host" in
    ""|*/*|*\?*|*@*|*\#*|*" "*)
        say "MAILBOX_DEMO_PUBLIC_URL is an https address without a path, a query or a user"
        exit 1 ;;
esac

rights=${MAILBOX_MCP_RIGHTS_SECONDS:-60}
case "$rights" in
    0*|*[!0-9]*)
        say "MAILBOX_MCP_RIGHTS_SECONDS is a whole number of seconds, 1 or more"
        exit 1 ;;
esac
files=${MAILBOX_DEMO_FILES:-0}
case "$files" in
    0|1) ;;
    *) say "MAILBOX_DEMO_FILES is 1 or 0, not $files"; exit 1 ;;
esac

command -v docker >/dev/null || { say "docker is missing"; exit 1; }
command -v curl >/dev/null || { say "curl is missing"; exit 1; }
$compose version >/dev/null 2>&1 || { say "docker compose is missing"; exit 1; }

version=${MAILBOX_VERSION:-$(sed -n 's/^version = "\(.*\)"$/\1/p' \
    "$root/packages/mailbox-service/pyproject.toml" | head -n 1)}
case "${MAILBOX_DEMO_SERVICE:-published}" in
    published)
        service_image="ghcr.io/benethos-hub/benethos-mailbox-service:$version"
        mcp_image="ghcr.io/benethos-hub/benethos-mailbox-mcp:$version" ;;
    local)
        service_image="benethos-mailbox-service:demo-connector"
        mcp_image="benethos-mailbox-mcp:demo-connector" ;;
    *) say "MAILBOX_DEMO_SERVICE is published or local, not $MAILBOX_DEMO_SERVICE"; exit 1 ;;
esac

if [ "${MAILBOX_DEMO_SERVICE:-published}" = local ]; then
    say "the images built from the checkout"
    docker build -q -f "$root/containers/images/mailbox-service/Dockerfile" \
        -t "$service_image" "$root" >/dev/null
    docker build -q -f "$root/containers/images/mailbox-mcp/Dockerfile" \
        -t "$mcp_image" "$root" >/dev/null
else
    say "the images of release $version"
    docker pull -q "$service_image" >/dev/null
    docker pull -q "$mcp_image" >/dev/null
fi

# An image without connected apps, or whose MCP server has no program
# oauth, cannot run this setup: asked before anything is removed or
# started.
if ! docker run --rm --entrypoint python "$mcp_image" -I -c \
        "import benethos_mailbox_mcp.programs.oauth" >/dev/null 2>&1 ||
    ! docker run --rm --entrypoint python "$service_image" -I -c \
        "import benethos_mailbox_service.data.connect as c; c.HydraAuthorizationServer" \
        >/dev/null 2>&1; then
    say "these images have no connected apps or no program oauth:" \
        "run with MAILBOX_DEMO_SERVICE=local"
    exit 1
fi

say "removing an earlier run"
sh down.sh --keep-images
mkdir -p secrets/tls

# What compose reads beside the compose file, also when it is run by hand.
cat > .env <<ENV
# Made by setup.sh of the demo with the connector.
MAILBOX_DEMO_SERVICE_IMAGE=$service_image
MAILBOX_DEMO_MCP_IMAGE=$mcp_image
MAILBOX_DEMO_PUBLIC_URL=$public
MAILBOX_DEMO_PUBLIC_HOST=$host
MAILBOX_MCP_RIGHTS_SECONDS=$rights
MAILBOX_DEMO_USER=$(id -u):$(id -g)
ENV

$compose pull --quiet stalwart postgres hydra-postgres hydra-public caddy

say "the passwords of the databases and Hydra's system secret"
$compose run --rm --no-deps -T tools /env/connector.py secrets
# The images read them as users of their own. Secrets of the demo, so
# readable.
chmod 444 secrets/database_admin_password secrets/hydra_database_password \
    secrets/database_password

say "a CA of the demo and a certificate for mail.demo.test"
$compose run --rm --no-deps -T tools /env/demo.py tls
# The service's user reads the CA, nothing else of it is secret.
chmod 644 secrets/tls/ca.pem

say "the role mailbox in PostgreSQL"
quiet $compose up -d --wait postgres
role=$(cat secrets/database_password)
# On stdin, so the password stands in no list of processes, and in a
# transaction that logs none of its statements. The role owns its schema
# and has no right beyond it, as in the production setup.
printf '%s\n' \
    "BEGIN;" \
    "SET LOCAL log_statement = 'none';" \
    "SET LOCAL log_min_duration_statement = -1;" \
    "SET LOCAL log_min_error_statement = 'panic';" \
    "CREATE ROLE mailbox LOGIN PASSWORD '$role' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT CONNECTION LIMIT 5;" \
    "COMMIT;" \
    "CREATE SCHEMA mailbox AUTHORIZATION mailbox;" \
    "REVOKE CONNECT, TEMPORARY ON DATABASE mailbox FROM PUBLIC;" \
    "GRANT CONNECT ON DATABASE mailbox TO mailbox;" |
    $compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U postgres -d mailbox
role=""

say "Hydra with its database"
quiet $compose up -d --wait hydra-public hydra-admin

say "the master key and the administrator of the service"
$compose run --rm --no-deps -T --entrypoint benethos-mailbox-service tools \
    keys generate > secrets/master_key
# The container's user reads it. A key of the demo, so readable.
chmod 444 secrets/master_key
# The demo keeps no recovery key: it is made anew each time.
quiet $compose run --rm -T mailbox-service keys init
one_time=$($compose run --rm -T mailbox-service users create-admin 2>/dev/null)

say "Stalwart with the mailboxes anna and ben"
stalwart_admin=$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')
STALWART_RECOVERY_ADMIN="admin:$stalwart_admin" quiet $compose up -d stalwart
STALWART_BOOTSTRAP_PASSWORD="$stalwart_admin" \
    $compose run --rm --no-deps -T -e STALWART_BOOTSTRAP_PASSWORD tools /env/prepare.py bootstrap
STALWART_RECOVERY_ADMIN="" quiet $compose up -d --force-recreate stalwart
$compose run --rm --no-deps -T tools /env/prepare.py accounts
# Stalwart takes the certificate and the rule at its next start.
quiet $compose restart stalwart

say "the mailbox service"
quiet $compose up -d --wait mailbox-service
SERVICE_ONE_TIME_PASSWORD="$one_time" \
    $compose run --rm --no-deps -T -e SERVICE_ONE_TIME_PASSWORD tools /env/demo.py service
# The demo's MCP server acts with a token. This one keeps none.
rm -f secrets/mcp.env
$compose run --rm --no-deps -T tools /env/demo.py seed
if [ "$files" = 1 ]; then
    $compose run --rm --no-deps -T tools /env/connector.py files
fi

say "no mail leaves the mail server"
if ! $compose run --rm --no-deps -T tools /env/inside.py; then
    say "mail could leave the mail server: the setup is removed"
    # shellcheck disable=SC2086
    $compose $all down --volumes --remove-orphans >/dev/null 2>&1 || true
    exit 1
fi

say "the MCP server and Caddy"
quiet $compose up -d --wait mailbox-mcp caddy

say "it checks itself, through Caddy on $door with the public host"
$compose run --rm --no-deps -T tools /env/connector.py status
fail() {
    say "FAIL  $1"
    exit 1
}
ask() {
    # The status, then the headers and the body, of a request through
    # Caddy as the public address reaches it.
    curl -s -i -H "Host: $host" "$@"
}
answer=$(ask -X POST -H "Content-Type: application/json" \
    -H "Accept: application/json, text/event-stream" \
    -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"setup","version":"0"}}}' \
    "$door/mcp")
printf '%s' "$answer" | head -n 1 | grep -q " 401" ||
    fail "/mcp without a token answers 401"
printf '%s' "$answer" | grep -i '^www-authenticate:' |
    grep -q "resource_metadata=\"$public/.well-known/oauth-protected-resource/mcp\"" ||
    fail "the 401 of /mcp names the document"
say "ok    /mcp without a token answers 401 and names the document"
answer=$(ask "$door/.well-known/oauth-protected-resource/mcp")
printf '%s' "$answer" | grep -q "\"resource\":\"$public/mcp\"" &&
    printf '%s' "$answer" | grep -q "\"authorization_servers\":\[\"$public/\"\]" ||
    fail "the document names the public address and the authorization server"
say "ok    the document names the public address and the authorization server"
answer=$(ask "$door/.well-known/oauth-authorization-server")
printf '%s' "$answer" | head -n 1 | grep -q " 200" &&
    printf '%s' "$answer" | grep -q "\"issuer\":\"$public/\"" ||
    fail "Hydra's document answers and names the public address"
say "ok    Hydra's document answers and names the public address"
ask -o /dev/null -w '%{http_code}' "$door/ui/login" | grep -q '^200$' ||
    fail "/ui/login answers"
say "ok    /ui/login answers"
for path in /v1/me /v1/status /health /admin/clients /admin/oauth2/introspect; do
    ask -o /dev/null -w '%{http_code}' "$door$path" | grep -q '^404$' ||
        fail "$path answers 404"
done
say "ok    the REST API, the health and Hydra's admin API answer 404"

cat >&2 <<DONE

The demo with the connector runs.
  Local port:   $door, for the proxy that ends TLS for $public
  In a client:  $public/mcp
  Sign in:      $public/ui, as admin
  Password:     in $here/secrets/service-admin
  Before a client connects: sign in, and add a second factor on the
  page Second factor.
  Remove it:    sh $here/down.sh
DONE
