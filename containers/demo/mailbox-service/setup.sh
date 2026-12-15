#!/bin/sh
# Makes the demo anew: Stalwart with the mailboxes anna and ben of
# invented mail, the mailbox service in front of it with an
# administrator, a user guest that reads ben alone, and the settings of
# the MCP server. Last it shows that no mail leaves the mail server, and
# removes the demo if one could.
#
# Needs Docker with compose and a POSIX shell: on Linux, in WSL, or in
# Git Bash with Docker Desktop. Run from anywhere in the checkout:
#   sh containers/demo/mailbox-service/setup.sh
#
# It runs the release of the service this checkout names. MAILBOX_VERSION
# names another, MAILBOX_DEMO_SERVICE=local builds the images from the
# checkout instead. It removes an earlier demo first. What it makes stays
# in secrets/ beside it, never versioned. down.sh removes it all.

set -eu
umask 077
# Git Bash would turn /env/demo.py into a Windows path.
export MSYS_NO_PATHCONV=1

say() { printf 'setup: %s\n' "$1" >&2; }

# The folder as Docker on this system reads it: Git Bash has pwd -W.
cd "$(dirname "$0")"
here=$(pwd -W 2>/dev/null || pwd)
root="$here/../../.."
cd "$here"
compose="docker compose"
all="--profile tools --profile mcp"

command -v docker >/dev/null || { say "docker is missing"; exit 1; }
$compose version >/dev/null 2>&1 || { say "docker compose is missing"; exit 1; }

version=${MAILBOX_VERSION:-$(sed -n 's/^version = "\(.*\)"$/\1/p' \
    "$root/packages/mailbox-service/pyproject.toml" | head -n 1)}
case "${MAILBOX_DEMO_SERVICE:-published}" in
    published)
        service_image="ghcr.io/benethos-hub/benethos-mailbox-service:$version"
        mcp_image="ghcr.io/benethos-hub/benethos-mailbox-mcp:$version" ;;
    local)
        service_image="benethos-mailbox-service:demo"
        mcp_image="benethos-mailbox-mcp:demo" ;;
    *) say "MAILBOX_DEMO_SERVICE is published or local, not $MAILBOX_DEMO_SERVICE"; exit 1 ;;
esac

say "removing an earlier demo"
if [ -e .env ]; then
    # shellcheck disable=SC2086
    $compose $all down --volumes --remove-orphans >/dev/null 2>&1 || true
fi
rm -rf secrets
mkdir -p secrets/tls

# What compose reads beside the compose file, also when it is run by hand.
cat > .env <<EOF
# Made by setup.sh of the demo.
MAILBOX_DEMO_SERVICE_IMAGE=$service_image
MAILBOX_DEMO_MCP_IMAGE=$mcp_image
MAILBOX_DEMO_USER=$(id -u):$(id -g)
EOF

if [ "${MAILBOX_DEMO_SERVICE:-published}" = local ]; then
    say "the images built from the checkout"
    docker build -q -f "$root/containers/images/mailbox-service/Dockerfile" \
        -t "$service_image" "$root" >/dev/null
    docker build -q -f "$root/containers/images/mailbox-mcp/Dockerfile" \
        -t "$mcp_image" "$root" >/dev/null
    $compose pull --quiet stalwart
else
    say "the images of release $version"
    # shellcheck disable=SC2086
    $compose $all pull --quiet
fi

say "a CA of the demo and a certificate for mail.demo.test"
$compose run --rm -T tools /env/demo.py tls
# The service's user reads the CA, nothing else of it is secret.
chmod 644 secrets/tls/ca.pem

say "the master key and the administrator of the service"
$compose run --rm --no-deps -T mailbox-service keys generate > secrets/master_key
# The container's user reads it. A key of the demo, so readable.
chmod 444 secrets/master_key
# The demo keeps no recovery key: it is made anew each time.
$compose run --rm --no-deps -T mailbox-service keys init >/dev/null 2>&1
one_time=$($compose run --rm --no-deps -T mailbox-service users create-admin 2>/dev/null)

say "Stalwart with the mailboxes anna and ben"
stalwart_admin=$(od -An -tx1 -N16 /dev/urandom | tr -d ' \n')
STALWART_RECOVERY_ADMIN="admin:$stalwart_admin" $compose up -d stalwart >/dev/null 2>&1
STALWART_BOOTSTRAP_PASSWORD="$stalwart_admin" \
    $compose run --rm -T -e STALWART_BOOTSTRAP_PASSWORD tools /env/prepare.py bootstrap
STALWART_RECOVERY_ADMIN="" $compose up -d --force-recreate stalwart >/dev/null 2>&1
$compose run --rm -T tools /env/prepare.py accounts
# Stalwart takes the certificate and the rule at its next start.
$compose restart stalwart >/dev/null 2>&1

say "the mailbox service"
$compose up -d --wait mailbox-service >/dev/null 2>&1
SERVICE_ONE_TIME_PASSWORD="$one_time" \
    $compose run --rm -T -e SERVICE_ONE_TIME_PASSWORD tools /env/demo.py service
$compose run --rm -T tools /env/demo.py seed

say "no mail leaves the mail server"
if ! $compose run --rm -T tools /env/inside.py; then
    say "mail could leave the mail server: the demo is removed"
    # shellcheck disable=SC2086
    $compose $all down --volumes --remove-orphans >/dev/null 2>&1 || true
    exit 1
fi

cat >&2 <<EOF

The demo runs.
  Sign in:   http://127.0.0.1:37080/ui
  User:      admin
  Password:  in $here/secrets/service-admin
  The MCP server: docker compose --profile mcp up -d, in this folder
  Remove it: sh $here/down.sh
EOF
