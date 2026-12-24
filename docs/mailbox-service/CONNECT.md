# Connected apps in operation

> **Beta, version 0.20.0.** Usable with real accounts. A breaking change
> of the API or the configuration is announced in the changelog. Stored
> data is carried forward by migrations.

> **Experimental:** it may change a lot or go away. [What that means](../EXPERIMENTAL.md).

A connected app is an AI assistant, such as Claude or ChatGPT, that a
person adds by the address of the MCP server alone. The person signs in
through the assistant with their own user of the service and allows it,
and nobody makes a token by hand. The design is in
[CONCEPT.md](CONCEPT.md), section 7.9. This document is for whoever
runs the service.

Three programs take part. **The service** is the mailbox service: it
reaches the mail, shows the sign-in and the consent, and decides what a
user may do. **Ory Hydra** is the authorization server: it registers an
assistant and issues and renews its tokens. **The MCP server** offers
the tools to the assistant. It runs as the program `oauth`
(`benethos-mailbox-mcp oauth`), where each caller brings a token of its
own, and calls the service with it. A **connection** is what one user
allowed one assistant.

## What it needs

- **PostgreSQL.** Connected apps run on a database server only, for the
  service and for Hydra. The production folder below brings both.
- **A public HTTPS address.** The assistants reach the MCP server from
  their own servers, so the address must be reachable from the
  internet, with a certificate they trust.
- **A second factor per user.** A user connects only with a password
  and a second factor, an authenticator app or a passkey, set up on the
  user's own page in the UI.

## Switch it on

The folder
[containers/production/mailbox-service-with-mcp-connector/](../../containers/production/mailbox-service-with-mcp-connector/README.md)
runs all of it with the published images: the service on PostgreSQL,
Caddy for HTTPS, Hydra with a database of its own, and one MCP server
instance, the program `oauth`, at `/mcp/connector`. Hydra's admin API,
which asks for no credential, runs in a container of its own that the
service alone reaches. An instance is one
running MCP server under a path of its own. Its README has every
command. In short:

1. **Get the folder** into a directory of its own, as its README shows.
2. **Set two values in `.env`:** `MAILBOX_VERSION`, the version of the
   images, and `MAILBOX_DOMAIN`, the public host name. The domain's
   DNS points at this host, and ports 80 and 443 are open.
3. **Run `sh setup.sh`.** It makes every secret once, the master key,
   the database passwords and Hydra's secrets, and never prints one. It
   prints the recovery key and a one-time password for `admin`.
4. **Sign in** at `https://<domain>/ui` as `admin`, choose a password
   and add a second factor on the page Second factor.
5. **Make a user per person** who will connect an assistant, with the
   rights that person needs. Each sets a password and a second factor.

The folder takes the place of
[Mailbox in operation](../../containers/production/mailbox-service/README.md)
on a host. Both use the same ports, so only one runs.

## Add an assistant

In the assistant, add a connector of your own with the whole address:

```
https://<domain>/mcp/connector
```

The path belongs to it. The domain alone leads to the service, not to
the MCP server. The assistant finds Hydra by itself, registers, and
opens the sign-in of the service. The person signs in with the password
and the second factor. The consent page names the assistant, the hosts
its sign-in goes back to and what it will be able to do. **Allow**
connects it.

The assistant then gets the tools the rights of that user give, as an
API token of the same user would. It cannot make an API token, set a
password or remove a second factor, make or change a webhook, or read
or change the settings of the service, also where the user may.

## See and end a connection

On the page of the user, tab Access, the section **Connected apps**
lists each assistant the user allowed, since when, and the hosts its
sign-in goes back to. **End** locks it out at once, and the sends it
left waiting in the outbox are cancelled, one in an attempt at that
moment as soon as the attempt did not send. A connection ended at Hydra
alone, not through the service, is locked out within 30 seconds. A user ends their own
connections without a right. An administrator ends another user's with
the right `end_connection`, in `users.manage`
([PERMISSIONS.md](PERMISSIONS.md)).

Over the REST API: `GET /v1/users/{user_id}/connections` and
`DELETE /v1/users/{user_id}/connections/{app_id}`. Deleting a user ends
the user's connections as well.

## When a user's rights change

A right taken away holds at once in the service, whatever the assistant
shows. The MCP server asks for a caller's rights again at the first
request after `MAILBOX_MCP_RIGHTS_SECONDS`, 60 by default, and offers the
tools that fit from then on. Whether an assistant lists them anew is up
to the assistant.

**What the MCP specification says.** A server that announces
`tools.listChanged` tells that it will send a notification when its tools
change. When they do, it SHOULD send `notifications/tools/list_changed`.
The specification shows a client that then asks `tools/list` again, in its
message flow, and demands it nowhere. How the notification reaches a
client depends on the version:

- Up to 2025-11-25, over streamable HTTP: a client MAY open a stream for
  the server's messages with a GET. Without it a message between two
  requests has no way to the client.
- From 2026-07-28: a client opens the stream with `subscriptions/listen`
  and names `toolsListChanged`. The server SHOULD tell the clients that
  did, and MUST NOT send what a client did not ask for.

The MCP server announces the changes, and serves both ways.

**What the assistants do.** Measured on 2026-12-24 with Claude as a
connector, in Claude Desktop and in the browser, and with ChatGPT on the
web, the interval at 10 seconds. Neither opened a stream for the server's
messages, so none heard of a change.

| Change | In a running chat | In a new chat |
|---|---|---|
| a right taken away | the tool is still shown. A call is refused by the MCP server, which names the missing right, and nothing reaches the service | the tool is gone |
| an account taken away | `list_accounts` no longer lists it, a call with its old id gets `not_found` | the same |
| a right given | nothing by itself. In ChatGPT the refresh button of the connector in its settings brings the tool | Claude has the tool. In ChatGPT refresh the connector first |

So after giving a right, tell the person to start a new chat in Claude, or
to refresh the connector in the settings of ChatGPT. A smaller
`MAILBOX_MCP_RIGHTS_SECONDS` makes the MCP server know sooner. It does not
make an assistant list the tools anew.

## How long a connection lasts

| What | Lifetime |
|---|---|
| An access token, sent with each call | 1 hour |
| A refresh token, which renews the access token | 30 days, each renewal gives a new one with 30 days again |
| The previous refresh token after a renewal | 30 seconds more |

An assistant in use renews by itself and stays connected. A connection
unused for 30 days cannot renew, since its refresh token has expired.
Its consent stays, so the user's page lists it until someone ends it.
The person then adds the assistant again.

The 30 seconds keep a renewal safe that the assistant repeats because
its answer was lost. Ending a connection still ends every token of it
at once, inside those seconds too.

The connections live in Hydra's database. Restarting a container, or
the host, ends none of them.

## Hydra's janitor

Hydra keeps every token it issued until something removes it. The
janitor removes expired tokens and failed sign-ins, never a connection
and never a client. A client is an assistant as Hydra registered it.
Run it once a day from a scheduler of the host, in the folder:

```sh
docker compose run --rm hydra-janitor
```

It reads the same lifetimes as Hydra, so it removes a refresh token only
after its 30 days.

An assistant that registers becomes a client in Hydra's database. A
client alone reaches nothing: the service takes only the token of a
connection a user allowed. The registration is open to anyone, and
Caddy in the folder takes a request to Hydra of 64 KB at most. The
service removes once a day every client registered more than a day ago
that no connection of a user names, also one registered by hand. A
client the service should keep has a connection, or is registered
again when needed. The activity log names how many went
(`connect.apps_removed`).

## Backup and update

The service and Hydra each keep a database of their own, and each needs
its own backup:

```sh
# the service, while it runs
docker compose exec mailbox-service benethos-mailbox-service backup /data/backup.mbx &&
  docker compose cp mailbox-service:/data/backup.mbx . &&
  docker compose exec mailbox-service rm /data/backup.mbx

# Hydra, while it runs
docker compose exec -T hydra-postgres pg_dump -U postgres -d hydra -Fc > hydra.dump
```

`backup` writes over no file. So the one in the volume goes once it is
copied out, and a backup that failed copies nothing.

The backup of the service opens only with its master key or the
recovery key. Hydra seals its data with the secret in
`secrets/hydra.env`: keep that file with the dump. Hydra's dump goes
back over its tables while Hydra is stopped, and with the same
`secrets/hydra.env` the connections work on and renew.
A restore goes into an empty schema, as the folder's README shows
under
[Operation](../../containers/production/mailbox-service-with-mcp-connector/README.md#operation).

An update of the service: set `MAILBOX_VERSION` in `.env` to the new
version, then `docker compose pull && docker compose up -d`. A new
version of the folder may name a newer Hydra in `compose.yaml`. Take a
dump first, fetch the folder's files as its README shows, keeping
`.env`, `service.env` and `secrets/`, then `docker compose up -d`.
Hydra's migration brings its database forward before Hydra starts.

## Move an installation here

An installation that runs from
[Mailbox in operation](../../containers/production/mailbox-service/README.md)
moves its records into this folder by a backup and a restore. The two
folders share no volume and no project name. The installation's own
folder stays as it is until the move is done, as the way back.

1. **On PostgreSQL first.** Where the installation still runs on
   SQLite, move it to PostgreSQL in its own folder, as its README
   describes under
   [Move to PostgreSQL](../../containers/production/mailbox-service/README.md#move-to-postgresql).
2. **Take a backup** there, check it and copy it out:

   ```sh
   docker compose exec mailbox-service benethos-mailbox-service backup /data/backup.mbx &&
     docker compose exec mailbox-service benethos-mailbox-service backup verify /data/backup.mbx &&
     docker compose cp mailbox-service:/data/backup.mbx . &&
     docker compose exec mailbox-service rm /data/backup.mbx
   ```

3. **Stop it:** `docker compose down`. Its volumes stay.
4. **Get this folder** into a directory of its own, set `.env` as above,
   and copy settings of your own from the old `service.env` into the
   new one. The lines that name the database stay behind: this folder
   sets them.
5. **Bring the master key along** before the setup, keeping its owner:

   ```sh
   mkdir -p secrets
   sudo cp -p <old folder>/secrets/master_key secrets/master_key
   ```

   `setup.sh` keeps a master key that is there. Without the same key the
   backup does not open.
6. **Run `sh setup.sh`.** It makes a new, empty installation with the
   old master key. Its first administrator is replaced in step 8.
7. **Set its schema aside:**

   ```sh
   docker compose stop mailbox-service mcp-connector
   docker compose exec postgres psql -U postgres -d mailbox \
     -c "ALTER SCHEMA mailbox RENAME TO mailbox_before" \
     -c "CREATE SCHEMA mailbox AUTHORIZATION mailbox"
   ```

8. **Restore the backup.** It goes into the volume through the service's
   own user, so `restore` can read it, readable by that user alone:

   ```sh
   docker compose run --rm -T --entrypoint sh mailbox-service \
     -c 'umask 077 && cat > /data/backup.mbx' < backup.mbx
   docker compose run --rm mailbox-service backup verify /data/backup.mbx
   docker compose run --rm mailbox-service restore /data/backup.mbx
   docker compose up -d
   docker compose exec mailbox-service rm /data/backup.mbx
   ```

9. **Drop the set-aside schema** once the service runs and a new backup
   is taken:
   `docker compose exec postgres psql -U postgres -d mailbox -c "DROP SCHEMA mailbox_before CASCADE"`.

Users, accounts, tokens and the audit come along. API tokens keep
working, and MCP server instances with a token of their own move with
their blocks, tokens and routes as
[Further MCP server instances](../../containers/production/mailbox-service-with-mcp-connector/README.md#further-mcp-server-instances)
shows.

## Files an assistant attaches

An assistant can attach a file to a mail by its content or by a URL,
which the MCP server fetches and hands to the service, so the file
does not pass through the model. The MCP server fetches only below an
address the service allows the user, and with none it fetches nothing.
The addresses are two lists, both empty at first:

- **For every user:** `attach_urls` on the page Settings, in the group
  Sending and webhooks, or `MAILBOX_SERVICE_ATTACH_URLS` in
  `service.env` before the first start, a JSON list such as
  `["https://files.example.org/shared/"]`.
- **For one user:** on that user's page, by an administrator, or by the
  user on the tab Settings of their own page with the right
  `attach.own`.
  The list is edited in the page and saved once, after the password of
  whoever saves it once more, and a code or a passkey with a second
  factor. The API reads a list and changes none.

Each address is `https`, or `http` for this machine alone, with the
start of a path and no user, query or fragment. A URL lies below one
when its scheme, host and port match and its path starts with the
address's. Name a place that holds only what may leave, such as a
share for this purpose, never a whole host. The MCP server reads the
lists with the user's rights and takes a change when it next asks for
those. How many files it fetches at once it sets itself,
`MAILBOX_MCP_ATTACH_FETCHES_AT_ONCE` and
`MAILBOX_MCP_ATTACH_FETCHES_PER_CALLER` in the environment of
`mcp-connector` in `compose.yaml`, 8 and 2 unless set.

In the folder of this page the MCP server fetches from no other host
until you let it: its networks have no way out, whatever the lists
allow. The network to add is in
[Files an assistant attaches](../../containers/production/mailbox-service-with-mcp-connector/README.md#files-an-assistant-attaches).
A file attached by its content needs none.

## When it does not connect

- **The assistant finds no MCP server.** The address lacks its path.
  Enter `https://<domain>/mcp/connector`.
- **The sign-in refuses the person.** The user lacks a second factor
  or a password, is disabled, or may not sign in to the UI. The audit
  keeps `connect.user_refused`. Set up what is missing on the user's
  page.
- **The sign-in refuses the assistant.** Its sign-in goes back to a
  host the service does not know. The default allows `claude.ai` and
  `chatgpt.com`. Another assistant's host is added on the page
  Settings, or with `settings set` on the host. The audit keeps
  `connect.app_refused`.
- **Hydra refuses the registration.** A registration that names an
  address of a private range or a name that leads to one, such as a
  `jwks_uri` in your own network, gets `400`. Anyone may register, so
  Hydra asks no address there (`CLIENTS_HTTP_DISALLOW_PRIVATE_IP_RANGES`
  in `compose.yaml`). Claude and ChatGPT name none. The address a
  sign-in goes back to is not one of them: Hydra does not ask it.
- **Every call answers `401` after the sign-in.** The service did not
  take the token. Where Hydra named a user and an app, the service log
  names why in `auth.connection_refused`: it is for another address, or
  its user may not connect now. `docker compose logs mailbox-service`
  shows it. A token Hydra does not take, such as one that ran out,
  leaves no line, as a wrong API token does.
- **The service answers `503`.** Hydra does not answer. `GET /v1/status` says
  so in `authorization_server`, and the card Service of the overview
  names it. `docker compose ps` shows whether Hydra runs.

The service asks Hydra about every bearer token that is not one of its
API tokens. Hydra logs each token it does not take at the level error,
so its log fills with such lines from tokens that ran out or were
ended. They are no fault. The log holds no live token, but keep access
to Docker as tight as access to the secrets.

## Settings

The folder sets every setting connected apps need. The settings with
their defaults, and what `serve` refuses, are in
[CONCEPT.md](concept/connect.md#settings), section 7.9.

Four of them change while the service runs: the hosts a sign-in may go
back to, the loopback, the second factor, and the MCP servers whose
tokens the service takes. A new installation takes them from
`service.env` and `compose.yaml` at its first start, and from then on
the page Settings and `settings set` change them
([CONCEPT.md](concept/settings.md#where-the-changeable-settings-come-from),
section 7.10). An installation made before keeps reading them from the
configuration until `settings import`. The address of the folder's
MCP server always applies, as `compose.yaml` names it, and follows the
domain. A further MCP server, the program `oauth` again, is added on the page. An
authorization server of your own keeps the previous refresh token
valid for a grace time, as Hydra here does for 30 seconds.
