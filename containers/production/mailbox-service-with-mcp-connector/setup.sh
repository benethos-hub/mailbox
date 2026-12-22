#!/bin/sh
# The first start of Mailbox with connected apps, the steps of README.md
# in one run: .env from its template, the master key, the service's
# database and its role, Hydra's database, its role and its secrets, the
# keys in the database, the first administrator, then the start. Needs
# docker with compose.
#
#   sh setup.sh
#
# A second run changes nothing that exists: it keeps .env, the master
# key, the roles and Hydra's secrets, and only starts what is not
# running. The recovery key and the one-time password of the
# administrator are shown once, at the first run.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
cd "$here"

say() { printf '%s\n' "$*"; }
command -v docker >/dev/null || { say "setup: docker is missing"; exit 1; }

if [ ! -e .env ]; then
    cp .env.example .env
    chmod 600 .env
    say "Wrote .env from .env.example."
fi
# What compose.yaml cannot do without, asked before anything starts.
for setting in MAILBOX_VERSION MAILBOX_DOMAIN; do
    if ! grep -qs "^$setting=." .env; then
        say "setup: set $setting in .env (README.md, \"The first start\")"
        exit 1
    fi
done

# The folders compose mounts, made here so that docker does not make
# them as root: the routes of further MCP server instances, their
# tokens, and a certificate of your own for MAILBOX_TLS=files.
mkdir -p caddy.d secrets/mcp secrets/tls

# The master key: a file only the container user (uid 10001) reads. The
# passwords of the two databases, made below.
for file in master_key database_password database_admin_password \
    hydra_database_admin_password; do
    [ -e "secrets/$file" ] || : >"secrets/$file"
done
chmod 700 secrets secrets/mcp
# Caddy runs as root without capabilities: it reads secrets/tls only if
# the folder is open to it, and the key only if root owns it.
chmod 755 secrets/tls
if [ -e secrets/tls/server.key ]; then
    # Both in the container: from the second run on the key is root's.
    docker run --rm -v "$here/secrets/tls:/certs" caddy:2 \
        sh -c "chown 0 /certs/server.key && chmod 600 /certs/server.key"
fi
image=$(docker compose config --images | grep benethos-mailbox-service)

# Keeps stdin as secrets/$1, owned by the container user and readable by
# it alone. The image changes the owner, so this needs no sudo, and
# Docker Desktop ignores it. The file takes its name last: a run cut off
# before leaves none, and the next run makes it.
keep() {
    new="secrets/.$1.new"
    rm -f "$new"
    cat >"$new"
    [ -s "$new" ] || { say "setup: nothing to keep as secrets/$1"; exit 1; }
    chmod 400 "$new"
    docker run --rm --user 0 --entrypoint chown \
        -v "$here/secrets:/secrets" "$image" 10001 "/$new"
    mv -f "$new" "secrets/$1"
}
password() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }

if [ ! -s secrets/master_key ]; then
    say "Making the master key"
    docker run --rm "$image" keys generate | keep master_key
fi

# The superusers' passwords, for the owner alone. The images read them
# as root at each start, before they change to their user postgres.
for file in database_admin_password hydra_database_admin_password; do
    if [ ! -s "secrets/$file" ]; then
        password >"secrets/$file"
        chmod 600 "secrets/$file"
    fi
done

if [ ! -s secrets/database_password ]; then
    say "Making the role mailbox in PostgreSQL"
    docker compose up -d --wait postgres
    role=$(password)
    # On stdin, so the password stands in no list of processes, and in a
    # transaction that logs none of its statements, so it stands in no
    # log of the server either, not even when it fails. The role owns
    # its schema and has no right beyond it, and the database is closed
    # to every other role. A run stopped before the password file was
    # written leaves the role: the next run takes it and gives it a new
    # password.
    printf '%s\n' \
        "BEGIN;" \
        "SET LOCAL log_statement = 'none';" \
        "SET LOCAL log_min_duration_statement = -1;" \
        "SET LOCAL log_min_error_statement = 'panic';" \
        "DO \$do\$ BEGIN IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'mailbox') THEN CREATE ROLE mailbox; END IF; END \$do\$;" \
        "ALTER ROLE mailbox LOGIN PASSWORD '$role' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT CONNECTION LIMIT 5;" \
        "COMMIT;" \
        "CREATE SCHEMA IF NOT EXISTS mailbox AUTHORIZATION mailbox;" \
        "REVOKE CONNECT, TEMPORARY ON DATABASE mailbox FROM PUBLIC;" \
        "GRANT CONNECT ON DATABASE mailbox TO mailbox;" |
        docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U postgres -d mailbox
    printf '%s' "$role" | keep database_password
fi

if [ ! -s secrets/hydra.env ]; then
    say "Making the role hydra in Hydra's PostgreSQL"
    docker compose up -d --wait hydra-postgres
    role=$(password)
    # As for the role mailbox. The role owns Hydra's database, which is
    # closed to every other role.
    printf '%s\n' \
        "BEGIN;" \
        "SET LOCAL log_statement = 'none';" \
        "SET LOCAL log_min_duration_statement = -1;" \
        "SET LOCAL log_min_error_statement = 'panic';" \
        "DO \$do\$ BEGIN IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'hydra') THEN CREATE ROLE hydra; END IF; END \$do\$;" \
        "ALTER ROLE hydra LOGIN PASSWORD '$role' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT CONNECTION LIMIT 20;" \
        "COMMIT;" \
        "ALTER DATABASE hydra OWNER TO hydra;" \
        "REVOKE CONNECT, TEMPORARY ON DATABASE hydra FROM PUBLIC;" \
        "GRANT CONNECT ON DATABASE hydra TO hydra;" |
        docker compose exec -T hydra-postgres psql -q -v ON_ERROR_STOP=1 -U postgres -d hydra
    # What Hydra and its janitor read: their database, and the secret
    # that seals Hydra's cookies and the secrets it keeps. Compose reads
    # the file, no container mounts it.
    dsn="postgres://hydra:$role@hydra-postgres:5432/hydra?sslmode=disable" # pragma: allowlist secret
    (
        umask 077
        printf '%s\n' "DSN=$dsn" "SECRETS_SYSTEM=$(password)$(password)" >secrets/hydra.env
    )
fi

say "Creating the keys in the database"
if made=$(docker compose run --rm -T mailbox-service keys init 2>&1); then
    say ""
    say "$made"
    say ""
    say "The first administrator, with a one-time password:"
    docker compose run --rm -T mailbox-service users create-admin
    say ""
elif printf '%s' "$made" | grep -q "already initialized"; then
    say "They exist already: no new recovery key, no new administrator."
    say "If an earlier run stopped before it showed a one-time password, make"
    say "the administrator now:"
    say "  docker compose run --rm mailbox-service users create-admin"
else
    say "$made"
    exit 1
fi

docker compose up -d --wait

domain=$(sed -n 's/^MAILBOX_DOMAIN=//p' .env)
say ""
say "Running. The UI: https://$domain/ui, sign in as admin."
say "The MCP server for an assistant: https://$domain/mcp/connector"
