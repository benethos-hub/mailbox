#!/bin/sh
# Makes Ory Hydra the authorization server of the live check of
# connected apps, anew: removes its database volume, starts PostgreSQL,
# lets Hydra make its tables, starts Hydra and waits until it answers.
# Needs docker with compose, openssl and curl.
#
#   sh containers/test-authorization-server/setup.sh
#
# What it keeps between runs, in secrets/ beside it (not versioned): the
# password of its database and Hydra's system secret, never printed.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
secrets="$here/secrets"
password="$secrets/db_password"
system="$secrets/system_secret"
hydra_env="$secrets/hydra.env"

say() { printf '%s\n' "$*"; }

for tool in docker openssl curl; do
    command -v "$tool" >/dev/null || { say "setup: $tool is missing"; exit 1; }
done

mkdir -p "$secrets"
chmod 0700 "$secrets"

umask 077
[ -e "$password" ] || openssl rand -hex 16 >"$password"
[ -e "$system" ] || openssl rand -hex 32 >"$system"
# The image of PostgreSQL reads the file as its own user.
chmod 0644 "$password"
{
    printf 'DSN=postgres://hydra:%s@postgres:5432/hydra?sslmode=disable\n' "$(cat "$password")"
    printf 'SECRETS_SYSTEM=%s\n' "$(cat "$system")"
} >"$hydra_env"
umask 022

compose() { docker compose -f "$here/compose.yaml" "$@"; }

say "Removing the authorization server and its volume, if there are any"
compose down -v >/dev/null 2>&1 || true

say "Starting PostgreSQL and Hydra"
compose up -d >/dev/null 2>&1 || { say "setup: compose did not start"; exit 1; }
tries=0
until curl -fsS -o /dev/null http://127.0.0.1:34445/health/ready 2>/dev/null; do
    tries=$((tries + 1))
    [ "$tries" -lt 60 ] || { say "setup: Hydra did not answer"; exit 1; }
    sleep 1
done
say "Ready: public API on 127.0.0.1:34444, admin API on 127.0.0.1:34445"
