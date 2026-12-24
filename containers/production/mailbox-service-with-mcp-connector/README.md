# <img src="../../../assets/brand/icon.svg" alt="" height="36" align="absmiddle"> Mailbox in operation with connected apps

> **Beta, version 0.20.0.** Usable with real accounts. A breaking change
> of the API or the configuration is announced in the changelog. Stored
> data is carried forward by migrations.

> **Experimental:** it may change a lot or go away. [What that means](../../../docs/EXPERIMENTAL.md).

The published images from the GitHub container registry, run with
compose, set up so that an AI assistant such as Claude or ChatGPT is
added by the address of the MCP server alone. Each person signs in
through the assistant with their own user of the service and a second
factor, and allows it. Nobody makes a token by hand. Nothing is built,
and no clone of the repository is needed: this folder is enough.

It takes the place of [Mailbox in operation](../mailbox-service/README.md)
on a host, with the same service, and adds what connected apps need:
PostgreSQL, Ory Hydra, which registers an assistant and issues and
renews its tokens, and the MCP server as the program `oauth`, where each
caller brings a token of their own. The two folders are alternatives:
both take the ports 80, 443 and the service's port.
[Connected apps in operation](../../../docs/mailbox-service/CONNECT.md)
describes running it, and the move of an installation from the other
folder.

**Contents**

- [What runs](#what-runs)
- [Get the folder](#get-the-folder)
- [The first start](#the-first-start)
- [Connect an assistant](#connect-an-assistant)
- [What is public](#what-is-public)
- [Further MCP server instances](#further-mcp-server-instances)
- [Files an assistant attaches](#files-an-assistant-attaches)
- [Hydra's janitor](#hydras-janitor)
- [Settings](#settings)
- [Operation](#operation)

| File | What it is |
|---|---|
| `compose.yaml` | the service on PostgreSQL, Caddy, Ory Hydra with its PostgreSQL and its janitor, the MCP server at `/mcp/connector` |
| `.env.example` | template of `.env`: the version, the profiles, the port, the domain, the certificate, how long the MCP server takes a caller's rights for granted |
| `service.env.example` | template of `service.env`: further settings of the service |
| `Caddyfile` | HTTPS in front, and the routes by path |
| `mcp.yaml` | the template of an MCP server instance, the same as in the other folder |
| `caddy.d/metrics.caddy.example` | keeps `/v1/metrics` from the outside at Caddy |
| `setup.sh` | the first start in one run |
| `secrets/` | made at the first start, never versioned: `master_key`, the passwords of the two databases, `hydra.env` with Hydra's database and its secret, `mcp/` the tokens of further instances, `tls/` a certificate of your own |

Needs Docker with compose 2.24 or newer (`docker compose version`), a
domain whose DNS names this host, and the ports 80 and 443 reachable
from the internet, so an assistant reaches the MCP server and the
sign-in.

## What runs

One compose project, `benethos-mailbox-connector`:

| Container | What it is |
|---|---|
| `mailbox-service` | the service, on PostgreSQL, with connected apps set up |
| `postgres` | PostgreSQL for the service |
| `caddy` | HTTPS on 80 and 443, routes by path |
| `hydra-postgres` | PostgreSQL for Hydra |
| `hydra-migrate` | brings Hydra's tables up to date at each start, then ends |
| `hydra-public` | Ory Hydra's public API: an assistant registers, signs in and gets its tokens |
| `hydra-admin` | Ory Hydra's admin API, for the service alone |
| `mcp-connector` | the MCP server, its program `oauth` as the command |
| `hydra-janitor` | removes expired tokens when started, see [Hydra's janitor](#hydras-janitor) |

The service listens on `127.0.0.1` of the host, Caddy on every address.
The databases, Hydra and the MCP server have no port on the host, and
every network but the one of the service and Caddy has no way out.
Hydra's admin API asks for no credential, so it runs in a container of
its own, on a network it shares with the service alone, beside Hydra's
database.

## Get the folder

Into an empty folder, from the repository at the tag of the release,
so the files fit the images of that version. For another version put
its tag into the address below, `v` and the version you set as
`MAILBOX_VERSION`. The branch `main` holds what the next release
brings, and its files may not fit a published image:

```sh
mkdir -p mailbox/caddy.d && cd mailbox
for file in compose.yaml Caddyfile .env.example service.env.example setup.sh README.md \
    mcp.yaml caddy.d/metrics.caddy.example; do
  curl -fsSL -o "$file" "https://raw.githubusercontent.com/benethos-hub/mailbox/v0.20.0/containers/production/mailbox-service-with-mcp-connector/$file"
done
```

## The first start

```sh
sh setup.sh
```

The first run writes `.env` from `.env.example` and stops: set
`MAILBOX_VERSION`, a release that holds connected apps (see
`CHANGELOG.md`), and `MAILBOX_DOMAIN`, then run it again. It makes the
master key, the roles `mailbox` and `hydra` with passwords of their own,
each database closed to every other role, Hydra's secret, the keys in
the database and the first user `admin`, then starts everything. It
prints the recovery key and the administrator's one-time password once:
keep the recovery key apart from the host. No password of a database is
printed. A second run changes nothing that exists.

Then sign in at `https://<domain>/ui` as `admin` with the one-time
password. The UI asks for a password of your own.

`secrets/master_key` holds the recovery key. Whoever has it and a backup
has the credentials. Keep a copy apart from the host
(`sudo cat secrets/master_key`).

## Connect an assistant

Each person who connects an assistant needs a user of the service with
a second factor, an authenticator app or a passkey, set up on the
user's own page in the UI. Without it the service refuses to allow the
connection.

In the assistant, add a connector with the address
`https://<domain>/mcp/connector`, with its path. The assistant finds
Hydra by itself, registers, and opens the sign-in of the service. The
person signs in, confirms the second factor and allows the assistant
for the mailboxes and rights the page shows. The connection is listed on
the user's page, and ending it there ends it at once.

## What is public

Caddy routes by path:

| Path | Goes to |
|---|---|
| `/mcp/connector`, `/.well-known/oauth-protected-resource` | the MCP server, and the document that names its authorization server |
| `/oauth2/*`, `/.well-known/oauth-authorization-server`, `/.well-known/openid-configuration`, `/.well-known/jwks.json`, `/userinfo` | Hydra's public API: registration, sign-in, tokens |
| everything else | the service: the UI, the REST API, its health |

Hydra's admin API is routed nowhere. The service reaches it on a
network the two share alone, and neither Caddy nor an MCP server
joins it.

Caddy sends `Strict-Transport-Security` for a year. A browser that was
at the address once asks it over HTTPS alone from then on. The header
names this host alone, not the names beneath it.

## Further MCP server instances

More instances run beside the connector, each acting as one user with an
API token, as in [Mailbox in operation](../mailbox-service/README.md#mcp-server-instances).
Take its `compose.override.yaml.example` and `caddy.d/mcp.caddy.example`
here with three changes:

1. An instance joins the networks `routes` and `inside` in place of
   `mailbox`. One with a port on the host, such as `mcp-assistant` of
   the template, joins `mailbox` as well: Docker publishes no port of a
   container whose networks are all internal.
2. Its path is not `/mcp/connector`.
3. `COMPOSE_PROFILES=mcp` in `.env`, since the instances start with the
   profile `mcp` alone.

## Files an assistant attaches

An assistant attaches a file by its content as the folder is. By a URL
the MCP server fetches it, below the addresses the service allows each
user ([CONNECT.md](../../../docs/mailbox-service/CONNECT.md#files-an-assistant-attaches)),
and here its networks have no way out, so every such fetch fails. The
folder ships closed on purpose (2026-12-22): a network with a way out
lets the process of the MCP server reach any host, not the files alone.
To let it reach the place your files lie, give it a network of its own in
`compose.override.yaml`:

```yaml
services:
  mcp-connector:
    networks:
      - files

networks:
  files:
```

Then `docker compose up -d`. From then on the MCP server reaches the
internet, and what it fetches is still bounded by those addresses
alone. Without a file to fetch, leave it closed.

## Hydra's janitor

Hydra keeps every token it issued until something removes it. The
janitor removes expired tokens and sign-ins that failed, never a
connection and never a registered assistant. Run it from a scheduler of
the host, e.g. once a day from cron in this folder:

```sh
docker compose run --rm hydra-janitor
```

The registration of an assistant is open to anyone, as an assistant
registers before anybody signs in. Caddy takes a request to Hydra of
64 KB at most, and Hydra takes no registration that names an address of
a private range and asks none itself. The service removes once a day the registrations older
than a day that no connection names
([CONNECT.md](../../../docs/mailbox-service/CONNECT.md#hydras-janitor)).

## Settings

The compose variables go into `.env`, see `.env.example`. Every other
setting of the service, `MAILBOX_SERVICE_*`, goes into `service.env`
(template `service.env.example`). The list:
[packages/mailbox-service/README.md](../../../packages/mailbox-service/README.md#settings).
`compose.yaml` sets the public address, the proxy, PostgreSQL and
connected apps.

The service reads `service.env` at its first start and takes most
settings into its database then. Such a setting changes afterwards on
the page **Settings** of the UI, or with
`docker compose exec mailbox-service benethos-mailbox-service settings set NAME VALUE`,
while the service runs. A line of `service.env` changed later is not
read for it. A change of `service.env` followed by
`docker compose up -d` applies to the settings read at the start alone.
Which those are, and the one step an installation made with 0.19.0
needs before the page changes anything:
[Where a setting changes](../../../packages/mailbox-service/README.md#where-a-setting-changes).

`MAILBOX_MCP_RIGHTS_SECONDS` in `.env` is how long the MCP server takes
a caller's rights for granted, 60 seconds by default and 1 at least.
After a change of a user's rights the MCP server knows of it after that
time at the latest. A right taken away holds at once in the service. An
assistant does not list its tools anew by itself:
[when a user's rights change](../../../docs/mailbox-service/CONNECT.md#when-a-users-rights-change).

A setting in `service.env` can be a secret, so close the file to the
other users of the host: `chmod 600 service.env`.

## Operation

```sh
docker compose ps
docker compose logs -f mailbox-service

# update: set MAILBOX_VERSION in .env to the new version, fetch the
# files of that version as below, then
docker compose pull && docker compose up -d

# backup of the service, while it runs
docker compose exec mailbox-service benethos-mailbox-service backup /data/backup.mbx &&
  docker compose cp mailbox-service:/data/backup.mbx . &&
  docker compose exec mailbox-service rm /data/backup.mbx

# backup of Hydra's database, while it runs
docker compose exec -T hydra-postgres pg_dump -U postgres -d hydra -Fc > hydra.dump

# restore of Hydra's database, over its tables, with Hydra stopped
docker compose stop hydra-public hydra-admin
docker compose exec -T hydra-postgres pg_restore -U postgres -d hydra \
  --clean --if-exists < hydra.dump
docker compose up -d
```

The container of the service gets no more than 2 GiB of memory, the
connector and every further instance of the MCP server 1 GiB,
`mem_limit` in `compose.yaml` and `mcp.yaml`, and no swap beside it,
`memswap_limit`. It is a net for the host, not a sizing: a container that asks for more is ended and starts
again. What a run measured, and how to raise a limit:
[SIZING.md](../../../docs/mailbox-service/SIZING.md). Caddy, Hydra and
the two PostgreSQL have no limit.

`docker compose pull` brings the fixes of Caddy and PostgreSQL within
their lines. Hydra's image names one version, so a pull brings no fix
of Hydra: a newer one comes with the compose file of a newer release.

`docker compose up` with a newer version migrates the database, and no
older version opens it again. Before an update take the backup as above,
while the old version still runs: it is the one to go back to.

An update takes `compose.yaml`, `mcp.yaml` and `Caddyfile` of the new
version as well, fetched from its tag as in
[Get the folder](#get-the-folder): such things as the limits on memory
stand in them. `.env`, `service.env`, `compose.override.yaml` and the
routes in `caddy.d/` are yours and stay. Caddy reads a new `Caddyfile`
after `docker compose restart caddy`.

The `compose.yaml` of 0.19.0 names the MCP server's program by a
setting that is gone: a later image does not start with it.

Hydra logs each token it does not take at the level error, such as one
that ran out. Those lines are no fault
([CONNECT.md](../../../docs/mailbox-service/CONNECT.md#when-it-does-not-connect)).

`backup` writes over no file. So the one in the volume goes once it is
copied out, and a backup that failed copies nothing.

The backup of the service holds its database. Hydra's dump holds the
registered assistants and the connections, sealed with the secret in
`secrets/hydra.env`: keep that file with the dump.

A restore of the service goes into an empty schema, with the service
stopped. The old schema is set aside first:

```sh
docker compose stop mailbox-service mcp-connector
docker compose exec postgres psql -U postgres -d mailbox \
  -c "ALTER SCHEMA mailbox RENAME TO mailbox_before" \
  -c "CREATE SCHEMA mailbox AUTHORIZATION mailbox"
docker compose run --rm -T --entrypoint sh mailbox-service \
  -c 'umask 077 && cat > /data/backup.mbx' < backup.mbx
docker compose run --rm mailbox-service restore /data/backup.mbx
docker compose up -d
docker compose exec mailbox-service rm /data/backup.mbx
```

Once the service runs on the restored schema and a new backup is
taken, drop the old one:

```sh
docker compose exec postgres psql -U postgres -d mailbox \
  -c "DROP SCHEMA mailbox_before CASCADE"
```

The backup goes into the volume through the service's own user, so
`restore` can read it, readable by that user alone.

Docker keeps at most 5 log files of 10 MB per container, the oldest
dropped first. `docker compose stop` waits up to 100 seconds for the
service: a request that waits for a mail server has 30 seconds to end, a
mail that is going out 60 more.
