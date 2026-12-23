# <img src="../../assets/brand/icon.svg" alt="" height="36" align="absmiddle"> Test authorization server

Ory Hydra in a container, with a PostgreSQL of its own, as the
authorization server of the live checks of connected apps,
`live/mailbox-service/connect.py` and `live/mailbox-mcp/mcp_oauth.py`
([docs/LIVE.md](../../docs/LIVE.md#connectpy)). The suite never
reaches it: there Hydra is a mock, and the authorization server in
memory stands in for it.

**Contents**

- [Set it up](#set-it-up)
- [What it is set to](#what-it-is-set-to)
- [Run it](#run-it)

## Set it up

Needs Docker with compose, `openssl` and `curl`, on Linux, macOS or in
WSL:

```
sh containers/test-authorization-server/setup.sh
```

The script makes the server anew each time. It removes the volume of
its database, starts PostgreSQL, lets Hydra make its tables, starts
Hydra and waits until it answers. Its public API is on
`127.0.0.1:34444`, its admin API on `127.0.0.1:34445`, the loopback
alone. Its database has no port on the host. Under WSL, the ports reach
Windows as well.

What it keeps in `secrets/` beside it (not versioned):

| File | Holds |
|---|---|
| `db_password` | the password of its database, made once, never printed |
| `system_secret` | Hydra's system secret, made once, never printed |
| `hydra.env` | both as Hydra reads them |

## What it is set to

- The issuer is `http://127.0.0.1:34444/`, on plain HTTP: Hydra runs
  with `--dev`, for a test alone.
- The sign-in and the consent go to the service a live check starts
  on `127.0.0.1:34480`: `/ui/connect/login` and `/ui/connect/consent`.
- Access tokens are opaque and asked for at the server, so a
  connection ended holds at once.
- Refresh tokens rotate. The previous one stays good for 30 seconds
  after a renewal (`OAUTH2_GRANT_REFRESH_TOKEN_ROTATION_GRACE_PERIOD`),
  so a renewal repeated after a lost answer keeps the connection. An
  ended connection takes both with it.
- An app registers itself (`/oauth2/register`), and the discovery names
  where.

A service of your own reaches it on PostgreSQL, such as the test
database, and on the port Hydra sends browsers to:

```
MAILBOX_SERVICE_STORAGE=postgres
MAILBOX_SERVICE_PUBLIC_URL=http://127.0.0.1:34480
MAILBOX_SERVICE_CONNECT_SERVER=hydra
MAILBOX_SERVICE_CONNECT_ADMIN_URL=http://127.0.0.1:34445
MAILBOX_SERVICE_CONNECT_RESOURCES=["<the address of the MCP server>"]
```

with the database's settings beside them. The live checks set these and
the rest in `live/common/connected_service.py`.

## Run it

```
docker compose -f containers/test-authorization-server/compose.yaml stop
docker compose -f containers/test-authorization-server/compose.yaml start
sh containers/test-authorization-server/down.sh   # remove it
```

`down.sh` removes the containers, the volumes and the network.
`secrets/` stays, so the next `setup.sh` gives
the same password and the same system secret.
