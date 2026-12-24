# <img src="../../../assets/brand/icon.svg" alt="" height="36" align="absmiddle"> Demo with the connector

> **Experimental:** it may change a lot or go away. [What that means](../../../docs/EXPERIMENTAL.md).

The mailbox service with the MCP server as a connector, to try from an
AI assistant such as Claude or ChatGPT. It is no package of its own: it
is the service with the MCP server as the program `oauth`, where each person
signs in through the app and allows it, and nobody makes a token by
hand. Behind one public address the assistant finds the MCP server, the
sign-in and the consent. The mail in it is invented, as in
[the demo](../mailbox-service/README.md). No real account belongs in
it, and no mail leaves it.

<picture>
  <source srcset="../../../assets/demo/mailbox-service-with-mcp-connector/architecture/architecture-dark.png" media="(prefers-color-scheme: dark)">
  <img src="../../../assets/demo/mailbox-service-with-mcp-connector/architecture/architecture.png" alt="An AI assistant such as Claude or ChatGPT reaches the demo through a tunnel or a proxy that ends TLS, at one public address. Caddy routes by path: /mcp to the MCP server as the program oauth, /oauth2 to Ory Hydra, which registers the app and issues and renews its tokens, and /ui to the mailbox service, where the person signs in with a second factor and allows the app. Never public are the REST API, which the MCP server calls, Hydra's admin API, which the service asks, the two PostgreSQL servers and the mail network, on which the service reaches Stalwart over IMAP and SMTP. The mailboxes anna and ben hold invented mail.">
</picture>

**Contents**

- [What runs](#what-runs)
- [What it needs](#what-it-needs)
- [Start it](#start-it)
- [Connect an assistant](#connect-an-assistant)
- [What is public](#what-is-public)
- [What stays inside](#what-stays-inside)
- [End a connection](#end-a-connection)
- [Remove it](#remove-it)
- [The files](#the-files)

## What runs

One compose project, `mailbox-demo-connector`:

| Container | What it is |
|---|---|
| `stalwart` | the mail server of `demo.test`, with the mailboxes `anna` and `ben` of invented mail |
| `postgres` | PostgreSQL for the service |
| `hydra-postgres` | PostgreSQL for the authorization server |
| `hydra-migrate` | brings Hydra's tables up to date at each start, then ends |
| `hydra-public` | Ory Hydra's public API, the authorization server of connected apps |
| `hydra-admin` | Ory Hydra's admin API, for the service alone |
| `mailbox-service` | the service on PostgreSQL, with connected apps set up |
| `mailbox-mcp` | the MCP server, its program `oauth` as the command |
| `caddy` | the one door, plain HTTP on `127.0.0.1:37443` |

Only Caddy publishes a port, on the loopback address. How connected
apps work, and what each part does:
[Connected apps](../../../docs/mailbox-service/concept/connect.md).

## What it needs

- Docker with compose, curl and a POSIX shell: on Linux, in WSL, or in
  Git Bash with Docker Desktop. A clone of this repository, since the
  setup uses scripts of [the demo](../mailbox-service/README.md), of the
  security test and the invented mail of the agents' live setup.
- **A public HTTPS address,** such as `https://connector.example`,
  without a path. An assistant reaches the connector from the internet,
  so a proxy or a tunnel ends TLS for that address and forwards every
  request to `http://127.0.0.1:37443`. The proxy passes on:
  - the `Host` of the public address, unchanged, since the MCP server
    takes no other,
  - every path, method, header and body as they came,
  - an answer as it streams, without waiting for its end.

  The door itself tells the parts behind it that the request came over
  HTTPS.

The service gets no more than 2 GiB of memory and the MCP server 1 GiB,
as in production: [SIZING.md](../../../docs/mailbox-service/SIZING.md).

A sign-in page behind a public address is reachable by anyone who has
the address. Remove the setup after a trial.

## Start it

```
MAILBOX_DEMO_SERVICE=local MAILBOX_DEMO_PUBLIC_URL=https://connector.example \
    sh containers/demo/mailbox-service-with-mcp-connector/setup.sh
```

`MAILBOX_DEMO_PUBLIC_URL` is the public address. `MAILBOX_DEMO_SERVICE=local`
builds the images of the service and the MCP server from the checkout.
Without it the setup takes the release this checkout names, and
`MAILBOX_VERSION=X.Y.Z` another one. Images without connected apps are
refused before anything is removed or started. An earlier run is
removed first, so each run starts anew.

Two more settings, both read by `setup.sh`:

| Variable | Default | What it does |
|---|---|---|
| `MAILBOX_DEMO_FILES` | `0` | `1` adds five mails from `ben` to `anna`, each with an invented PDF: 1, 3, 10 and 20 MiB, and 20 MiB and one byte. 20 MiB is the largest file `get_attachment` hands over with `as_file`, so they show what an assistant takes and how a file above the bound is refused. Claude took 10 MiB and ended the call of the 20 MiB: it takes about 12 MiB at the moment (2026-12-24) |
| `MAILBOX_MCP_RIGHTS_SECONDS` | `60` | how long the MCP server takes a caller's rights as asked before it asks again, in seconds, 1 or more. A small number makes the server know of a changed role sooner. It makes no assistant list the tools anew ([when a user's rights change](../../../docs/mailbox-service/CONNECT.md#when-a-users-rights-change)) |

What it makes:

- Stalwart with the mailboxes `anna@demo.test` and `ben@demo.test` and
  a test CA of its own. `anna` holds the invented mail of the agents'
  live setup, `ben` three mails of its own. Each mail arrived at the
  time it is dated, days back, so a search by day finds it on its day
  and the newest comes first.
- The service with its administrator `admin`, both mailboxes connected,
  and a user `guest` whose role reads `ben` alone.
- Hydra and the MCP server, set up for the public address. Hydra
  keeps the previous refresh token good for 30 seconds after a
  renewal, so a client that repeats a renewal whose answer it lost
  stays connected.

At the end the setup checks itself through the door, with the public
address as the `Host`: the MCP server answers `401` and names the
document of its sign-in, that document and Hydra's name the public
address, the sign-in page of the UI answers, and the REST API,
`/health` and Hydra's admin API answer `404`. The last lines name the
port, the address for a client, the sign-in and the file that holds
the password of `admin`, `secrets/service-admin`. The password is never
printed. The file holds `admin:` and the password after it.

## Connect an assistant

1. **Sign in** at `https://connector.example/ui` as `admin`, with the
   password from `secrets/service-admin`. It changes on your page, in
   the menu at your name, on the tab Settings.
2. **Add a second factor** on the page Second factor. A connection
   needs one: the UI is behind a public address here.
3. **Enter the address** `https://connector.example/mcp` in the
   assistant as a connector of your own.
4. **Allow it.** The assistant opens the sign-in of the service. Sign
   in with the password and the second factor. The consent names the
   app, the hosts it goes back to and what it will be able to do.
   Choose **Allow**.
5. **Try a tool.** Ask the assistant to list the accounts, or to search
   anna's mail for `Rechnung`.

The hosts a sign-in may go back to are those of Claude and ChatGPT, the
default of the service. The assistant gets the tools the rights of the
user who allowed it give, here those of `admin`.

## What is public

Caddy routes by path, and everything else answers `404`:

| Path | Goes to |
|---|---|
| `/mcp`, `/.well-known/oauth-protected-resource` and below it | the MCP server |
| `/oauth2/*`, `/.well-known/oauth-authorization-server`, `/.well-known/openid-configuration`, `/.well-known/jwks.json`, `/userinfo` | Hydra |
| `/ui`, `/ui/*` | the service: the sign-in, the consent and the configuration UI |

Never public: the REST API under `/v1`, its metrics among it, `/health`
of the service, and Hydra's admin API. The MCP server reaches the service
on a network of the containers alone. The service reaches Hydra's
admin API on a network the two share alone. Anyone may register an app
at Hydra, and a registration may name addresses Hydra asks itself. It
refuses those of a private range, so none of the containers beside it
is reached that way. Both databases and the
mail server sit on networks with no way out, and so do the service,
the MCP server and Hydra. Caddy alone joins a network with a way out,
for its port on the host, so a mail server added in the UI is one of
the demo's own, and an assistant attaches a file by its content alone:
the MCP server fetches none from a URL of another host.

## What stays inside

Stalwart delivers within `demo.test` alone and relays nothing. It
publishes no port and sits on a network of its own with no way out, so
no mail leaves it. Before the door opens, a check proves it: a
recipient outside is refused, a mail from anna to ben arrives, a send
through the service to the outside is refused, the queue is empty.
When the check fails, the setup removes everything and stops. The
same holds for a send an assistant asks for.

## End a connection

On the page of the user, tab Access, the section **Connected apps**
lists each app the user allowed. **End** locks the app out at once, and
the sends it left waiting in the outbox are cancelled.

## Remove it

```
sh containers/demo/mailbox-service-with-mcp-connector/down.sh
```

It removes the containers, volumes and networks of the project
`mailbox-demo-connector`, the images built with
`MAILBOX_DEMO_SERVICE=local`, `secrets/` and `.env`. Images pulled from
a registry stay. Stop the proxy or the tunnel as well.

The certificates of the demo hold for 90 days. After that no account
reads or sends mail any more: `setup.sh` makes the demo anew.

## The files

| File | What it is |
|---|---|
| `compose.yaml` | the containers above, and the `tools` container (profile `tools`) the setup runs its scripts in |
| `Caddyfile` | the door: its routes and the `404` for the rest |
| `setup.sh` | makes the setup anew and checks it |
| `down.sh` | removes it |
| `connector.py` | this setup's own steps: the passwords of the databases and Hydra, the mails with large files, and whether the service reaches Hydra |
| `.env` | made by `setup.sh`: the images, the public address, the seconds a caller's rights count and the user the scripts run as. Not versioned |
| `secrets/` | made by `setup.sh`: passwords, tokens, keys, the test CA. Not versioned |

The setup shares `demo.py` with
[the demo](../mailbox-service/), and `prepare.py`, `seed.py` and
`inside.py` with
[the security test](../../pentest/mailbox-service/). The invented mail
lives in
[containers/live/mailbox-agents/mail.py](../../live/mailbox-agents/mail.py).
