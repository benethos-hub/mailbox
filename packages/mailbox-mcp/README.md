# <img src="https://raw.githubusercontent.com/benethos-hub/mailbox/main/assets/brand/icon.svg" alt="" height="36" align="absmiddle"> Mailbox MCP

[![CI](https://github.com/benethos-hub/mailbox/actions/workflows/ci.yml/badge.svg)](https://github.com/benethos-hub/mailbox/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/benethos-hub/mailbox/badges/coverage.json&logo=githubactions&logoColor=white)](https://github.com/benethos-hub/mailbox/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/benethos-hub/mailbox?logo=opensourceinitiative&logoColor=white)](https://github.com/benethos-hub/mailbox/blob/main/LICENSE)
[![Python](https://img.shields.io/pypi/pyversions/benethos-mailbox-mcp?logo=python&logoColor=white)](https://pypi.org/project/benethos-mailbox-mcp/)

[![PyPI benethos-mailbox-service](https://img.shields.io/pypi/v/benethos-mailbox-service?label=PyPI%20benethos-mailbox-service&logo=pypi&logoColor=white)](https://pypi.org/project/benethos-mailbox-service/)
[![Container benethos-mailbox-service](https://img.shields.io/badge/ghcr.io-benethos--mailbox--service-2496ED?logo=docker&logoColor=white)](https://github.com/benethos-hub/mailbox/pkgs/container/benethos-mailbox-service)

[![PyPI benethos-mailbox-agents](https://img.shields.io/pypi/v/benethos-mailbox-agents?label=PyPI%20benethos-mailbox-agents&logo=pypi&logoColor=white)](https://pypi.org/project/benethos-mailbox-agents/)
[![Container benethos-mailbox-agents](https://img.shields.io/badge/ghcr.io-benethos--mailbox--agents-2496ED?logo=docker&logoColor=white)](https://github.com/benethos-hub/mailbox/pkgs/container/benethos-mailbox-agents)

[![PyPI benethos-mailbox-mcp](https://img.shields.io/pypi/v/benethos-mailbox-mcp?label=PyPI%20benethos-mailbox-mcp&logo=pypi&logoColor=white)](https://pypi.org/project/benethos-mailbox-mcp/)
[![Container benethos-mailbox-mcp](https://img.shields.io/badge/ghcr.io-benethos--mailbox--mcp-2496ED?logo=docker&logoColor=white)](https://github.com/benethos-hub/mailbox/pkgs/container/benethos-mailbox-mcp)

[![PyPI benethos-mailbox-client](https://img.shields.io/pypi/v/benethos-mailbox-client?label=PyPI%20benethos-mailbox-client&logo=pypi&logoColor=white)](https://pypi.org/project/benethos-mailbox-client/)

[![PyPI benethos-mailbox-common](https://img.shields.io/pypi/v/benethos-mailbox-common?label=PyPI%20benethos-mailbox-common&logo=pypi&logoColor=white)](https://pypi.org/project/benethos-mailbox-common/)

[![Sponsor](https://raw.githubusercontent.com/benethos-hub/.github/main/profile/badges/sponsor.svg)](https://github.com/sponsors/BeneODev)
[![PayPal](https://raw.githubusercontent.com/benethos-hub/.github/main/profile/badges/paypal.svg)](https://paypal.me/BeneODev)

[![benethos-mailbox-mcp on Glama](https://glama.ai/mcp/servers/benethos-hub/mailbox/badges/card.svg)](https://glama.ai/mcp/servers/benethos-hub/mailbox)

> **Beta, version 0.20.2.** Usable with real accounts. A breaking change
> of the API or the configuration is announced in the changelog. Stored
> data is carried forward by migrations.

<!-- mcp-name: io.github.benethos-hub/benethos-mailbox-mcp -->

The MCP server of Mailbox, on PyPI as `benethos-mailbox-mcp`. It gives
Claude and other AI assistants your mailboxes, whichever provider they
are at, as far as its token allows. It searches and reads mail, tells
what is new since it last looked, looks at attachments (PDF pages as
images), sorts messages, writes drafts and, if you let it, sends.

Mailbox is the mail client for AI agents and automations. It is
self-hosted and has five packages. This server is one of them and does
not work alone. It needs the service, which runs on your own machine or
server and holds the connections to your mail accounts.
**Install the service first:** [Install](https://github.com/benethos-hub/mailbox/blob/main/packages/mailbox-service/README.md#install)
and [First start](https://github.com/benethos-hub/mailbox/blob/main/packages/mailbox-service/README.md#first-start)
in its README, or as a [container](https://github.com/benethos-hub/mailbox/blob/main/packages/mailbox-service/README.md#container).

<picture>
  <source srcset="https://raw.githubusercontent.com/benethos-hub/mailbox/main/assets/mailbox-mcp/architecture/architecture-dark.png" media="(prefers-color-scheme: dark)">
  <img src="https://raw.githubusercontent.com/benethos-hub/mailbox/main/assets/mailbox-mcp/architecture/architecture.png" alt="Claude Desktop, Claude Code and other MCP clients call the tools of mailbox-mcp. A tool call passes the transport, stdio or streamable HTTP with a bearer token, the rights the service grants, one of the tools that read, sort, draft and send, and mail handed to the model as data. Every tool but server_status goes through mailbox-client to the REST API of mailbox-service, with its rights, recipient lists, daily limits and audit, and the service reaches the mail accounts. The server holds no mail password. It is three programs: token holds one token of the service, passthrough and oauth pass on each caller's own.">
</picture>

A request goes from the assistant over MCP to this server. From there
it goes with the client over REST to the service, and from the service
to the provider of the account.

| Package | Its part | How you get it |
|---|---|---|
| **`mailbox-mcp`** | This package. It turns the REST API of the service into tools for an AI assistant. It holds no mail password and no mail library. | [Getting started](#getting-started) |
| [`mailbox-client`](https://github.com/benethos-hub/mailbox/tree/main/packages/mailbox-client) | The Python client of the REST API. This server makes every request with it. | installed with this server |
| [`mailbox-service`](https://github.com/benethos-hub/mailbox/tree/main/packages/mailbox-service) | It holds the connections to your accounts and their credentials, encrypted. It offers one REST API for every provider and decides what a token may do. It has to be running. | [Install](https://github.com/benethos-hub/mailbox/blob/main/packages/mailbox-service/README.md#install), before this server |
| [`mailbox-common`](https://github.com/benethos-hub/mailbox/tree/main/packages/mailbox-common) | What the service, this server and the agents share. | installed with each of them |
| [`mailbox-agents`](https://github.com/benethos-hub/mailbox/tree/main/packages/mailbox-agents) | Small AI agents that sort and mark mail, on top of the client. They do not use this server. | not needed here |

> **The MCP server and the service must have the same version** to work
> together. Update both at once. The tool `server_status` with
> `details` names the service's version and whether it matches this
> server's (`versions_match`).

What the project is for: [the repository's README](https://github.com/benethos-hub/mailbox#readme).

**Contents**

- [What you can ask](#what-you-can-ask)
- [What it offers](#what-it-offers)
- [Getting started](#getting-started)
- [Claude Desktop extension](#claude-desktop-extension)
- [Install](#install)
- [A token for it](#a-token-for-it)
- [Claude Desktop without the extension](#claude-desktop-without-the-extension)
- [Claude Code](#claude-code)
- [Without a client](#without-a-client)
- [Three programs](#three-programs)
- [Options](#options)
- [Over HTTP](#over-http)
- [Several users on one server](#several-users-on-one-server)
- [Users who sign in through an app](#users-who-sign-in-through-an-app)
- [Log and timeouts](#log-and-timeouts)
- [Container](#container)
  - [With docker run](#with-docker-run)
  - [Beside a service in operation](#beside-a-service-in-operation)
- [Tools](#tools)
- [Licence](#licence)

## What you can ask

A few requests it handles today, across every account it was given:

- "What came in since last night?"
- "Show me all mail from Company XY between the 1st and the 15th of
  September."
- "Which mails with attachments came this week? Read the PDF and tell me
  what it is about."
- "Sum up the mails about the offer and write a draft reply."
- "Mark last week's newsletters as read and move them to the archive."

## What it offers

- **Every mail account, one set of tools.** IMAP with SMTP (GMX,
  web.de, T-Online, iCloud, your own mail server and many more),
  Microsoft 365 and Outlook.com, Gmail, JMAP servers such as Fastmail,
  and POP3. The service connects them, see its
  [providers](https://github.com/benethos-hub/mailbox/blob/main/README.md#providers).
- **It reads, sorts, writes and sends.** It searches in one account,
  several or all. It reads a mail or a whole conversation, asks what is
  new, looks at attachments, sorts and files, makes folders, writes
  drafts and sends. Each one is in [Tools](#tools).
- **The service decides what it may do.** The server acts as one user of
  the service, with that user's token, or as the program `passthrough`
  or `oauth` each client as its own user. It offers only the tools the token
  allows. A right granted or taken away in the service shows
  without a restart.
- **Guard rails for sending.** The rights decide whether it may send on
  its own or only leave drafts for a person to send. A grant can name
  the recipients it may write to and how many mails it may send a day.
  A mail to anyone else is refused. A send repeated within 24 hours is
  not sent twice.
- **Limits in place and time.** A grant can keep it to some accounts
  and some folders, and end after a week.
- **Traceable.** Every send is recorded in the service's audit: by
  whom, with which token, to whom and when.
- **Mail is data, not instructions.** Strangers wrote it, so its
  content reaches the model inside markers. The hidden parts of an HTML
  mail are left out. Each mail carries the receiving server's check of
  the sender's domain (`sender_check`).
- **No mail password.** The credentials stay in the service, encrypted.
  The program `token`, the default, holds one token of the service and
  nothing else. The programs `passthrough` and `oauth` hold each
  caller's token in memory and none of their own.
- **Two ways to run.** Over stdio, the MCP client starts it, and it ends
  with the client, or on Ctrl+C in a terminal. Over streamable HTTP, it
  runs as a server of its own, with a check of the host and a bearer
  token, which a bind beyond this machine requires for the program
  `token`. For `passthrough` and
  `oauth` each caller's own token is the guard.
- **Several ways to install.** As an extension in
  [Claude Desktop](#claude-desktop-extension), with `uvx` from
  [PyPI](#install), as a [container image](#container), or from the
  official MCP Registry.
- **A status tool.** `server_status` tells what runs, whether the
  service answers, whether it can work (`available: no` while it
  cannot reach its database or its authorization server) and whether
  the two versions match. It is offered always.

## Getting started

1. Install and start the service, and connect your accounts:
   [Install](https://github.com/benethos-hub/mailbox/blob/main/packages/mailbox-service/README.md#install)
   and
   [First start](https://github.com/benethos-hub/mailbox/blob/main/packages/mailbox-service/README.md#first-start)
   in the service's README.
2. Give the MCP server a user of its own with the rights it needs, and
   a token: [A token for it](#a-token-for-it).
3. Add it to your client: as an extension in
   [Claude Desktop](#claude-desktop-extension), with `uvx` in
   [Claude Code](#claude-code) or another client, or as a
   [server over HTTP](#over-http).

## Claude Desktop extension

The easiest way for Claude Desktop. Nothing else has to be installed.
Claude Desktop sets up the server with uv and Python of its own.

Before you start you need:

- `mailbox-service` running and reachable from this machine, with your
  accounts connected
- a token of a user with the rights the server should have, see
  [A token for it](#a-token-for-it).

Then:

1. Download
   [`benethos-mailbox-mcp.mcpb`](https://github.com/benethos-hub/mailbox/releases/latest/download/benethos-mailbox-mcp.mcpb)
   from the latest release, if the service runs that version. For a
   service of an older version, take `benethos-mailbox-mcp-<version>.mcpb`
   from the [release](https://github.com/benethos-hub/mailbox/releases)
   of that version.
2. Open the file with Claude Desktop, with a double click or in Claude
   Desktop under Settings, Extensions. It shows the extension as
   **Mailbox**. Install it.
3. Fill in its settings:

   | Field | What goes in |
   |---|---|
   | **Token** | The token. Required. |
   | **Address of the service** | Where the service runs. Keep `http://127.0.0.1:8080` when it runs on this machine with its defaults. Otherwise its address, such as `https://mail.example.org`. |
   | **Plain http to another machine** | Leave it off. Turn it on only for a service on another machine that has no https, such as one in a test machine of your own. The token then travels unencrypted. On this machine it is not needed. |
   | **Folders of files to attach** | Optional. Folders Claude may attach files from by their path, so a file does not pass through the chat, each added with Add directory. Folders of their own with only what may leave, never your home folder: anything in them can be sent. None: no path is read. |
   | **Addresses of files to attach** | Optional. Comma-separated addresses Claude may have a file fetched from to attach it, such as `https://files.example.org/shared/`. The port counts: without one, 80 for http and 443 for https. Empty: none. |

4. Make sure the extension is enabled and start a new chat. Ask, for
   example, which mail accounts it can see. The answer lists the
   accounts the token has rights on.

Each release carries the extension twice: as
`benethos-mailbox-mcp.mcpb`, the link above, which always leads to the
latest, and as `benethos-mailbox-mcp-<version>.mcpb`. An extension runs
the version of the server it was made with. Update it with the
service: download the file of the service's new version and open it the
same way.

The extension sets `MAILBOX_MCP_AS_FILE_BYTES` to 3,000,000 bytes, what
Claude Desktop takes of a file in one result (see [Options](#options)).

## Install

For Claude Desktop see [Claude Desktop extension](#claude-desktop-extension).
For other clients there is nothing to install either. An MCP client
starts it over stdio with [uv](https://docs.astral.sh/uv/)'s
`uvx benethos-mailbox-mcp==<version>` (see below). `<version>` is
always the version of your service. The foot of its configuration UI
names it once you are signed in. So do
`benethos-mailbox-service --version` where it is installed and
`GET /v1/health` with any valid token. Without
it, uvx takes the newest release, which may not match the service. To
have the command at hand:

```sh
uv tool install benethos-mailbox-mcp==<version>   # or: pipx install benethos-mailbox-mcp==<version>
benethos-mailbox-mcp --version
```

Its dependencies stay inside patch windows at the versions tested
last. An install with `uvx` or `pip` takes a patch of one of them by
itself and a new minor with a release of this package. Four keep a
floor instead, since mcp and pydantic decide their versions: uvicorn,
starlette, anyio and typing-extensions. A new minor of these arrives by
itself. The Claude Desktop extension and the container image run the
versions locked and tested when the release was made.

From a clone of the repository: `uv run --directory <path to the clone>
benethos-mailbox-mcp`. The path is the folder with `pyproject.toml` and
`uv.lock` at its top.

The container image is `ghcr.io/benethos-hub/benethos-mailbox-mcp`. See
[Container](#container).

The server is listed in the official MCP Registry as
`io.github.benethos-hub/benethos-mailbox-mcp`, with the PyPI package,
the container image and the Claude Desktop extension. An MCP client
that reads the registry finds it there. The image runs over stdio
there and needs `MAILBOX_SERVICE_URL` as the container reaches the
service, best an https address: in the container 127.0.0.1 is the
container itself.

## A token for it

The MCP server acts as one user of the service and can do exactly what
that user may. Give it a user of its own with only the rights it needs.
In the UI, at `http://127.0.0.1:8080/ui`, signed in as an administrator:

1. **Users**, **New user**. Give it a name, such as `claude-desktop`, and
   leave **Signs in to** at "the API only, with tokens".
2. Under **Grants**, tick the accounts it may use and its **Rights**,
   such as `mail.read`. Leave the **Service rights** empty.
3. **Create**. The new user's page opens.
4. On its tab **Access**, under **Tokens**, **New token**. Say what it is
   for, such as `laptop`. **Days valid** left empty means it does not
   expire. **Create token**.
5. Copy the token the page shows. It is shown this once.

Over the API, this example lets it read two accounts:

```sh
curl -X POST http://127.0.0.1:8080/v1/users \
  -H "Authorization: Bearer <admin token>" -H "Content-Type: application/json" \
  -d '{"name": "Claude", "grants": [{"accounts": ["acc_…", "acc_…"], "allow": ["mail.read"]}]}'
curl -X POST http://127.0.0.1:8080/v1/users/<user id>/tokens \
  -H "Authorization: Bearer <admin token>" -H "Content-Type: application/json" \
  -d '{"name": "claude-desktop"}'
```

The second answer holds the token. It is shown this once. The account
ids come from `GET /v1/accounts`.

Rights that matter here: `mail.read` to read and to ask what is new,
`mail.write` to sort and file, `drafts` to write drafts, `send` to send,
`mail.share` beside `mail.read` to hand an attachment to another service.
A grant can limit sending to certain recipients and a number per day
(**Send only to** and **Sends per day** in the UI).

The server needs no `accounts.read`. It learns its accounts from
`/v1/me`, which every token may call. That answer names each account the
token has any right on, and what it may do there. `accounts.read` would
add the full account records with the server settings, which the model
does not need.

## Claude Desktop without the extension

In `claude_desktop_config.json` (Settings, Developer, Edit Config):

```json
{
  "mcpServers": {
    "mailbox": {
      "command": "uvx",
      "args": ["benethos-mailbox-mcp==<version>"],
      "env": {
        "MAILBOX_SERVICE_URL": "http://127.0.0.1:8080",
        "MAILBOX_SERVICE_TOKEN": "<token>"
      }
    }
  }
}
```

`<version>` is the version of your service, see [Install](#install).
From a clone instead: `"command": "uv"` and
`"args": ["run", "--directory", "<path to the clone>", "benethos-mailbox-mcp"]`.
On Windows write the path with `\\` or `/`. Restart Claude Desktop after a
change.

## Claude Code

Claude Code starts the server itself, over stdio, with the service's
address and token:

```sh
claude mcp add mailbox \
  -e MAILBOX_SERVICE_URL=http://127.0.0.1:8080 \
  -e MAILBOX_SERVICE_TOKEN=<token> \
  -- uvx benethos-mailbox-mcp==<version>
```

`<version>` is the version of your service, see [Install](#install).

Or it connects to a server that already runs over HTTP, started as in
[Over HTTP](#over-http) or as an instance beside the service
([Container](#container)), with that server's bearer token. The
service's token stays with the server. On the same machine, over http:

```sh
claude mcp add --transport http mailbox http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer <bearer token>"
```

From another machine, over https, behind a TLS reverse proxy. The
address is the proxy's with the server's path, `MAILBOX_MCP_PATH`,
`/mcp` by default:

```sh
claude mcp add --transport http mailbox https://mcp.example.org/mcp \
  --header "Authorization: Bearer <bearer token>"
```

An instance beside the service in operation answers at the path of its
route in Caddy, which is its `MAILBOX_MCP_PATH`.

`--transport http` names the protocol, streamable HTTP, for both. Add
`-s user` to have it in every project. `claude mcp list` shows whether
it connects.

## Without a client

```sh
MAILBOX_SERVICE_URL=http://127.0.0.1:8080 MAILBOX_SERVICE_TOKEN=<token> benethos-mailbox-mcp
```

`benethos-mailbox-mcp --list-tools` prints every tool as a client lists
it, with its description, its parameters and its hints, as JSON, and
exits. It needs no service and no token. Each program prints its own
list: `benethos-mailbox-mcp passthrough --list-tools` and
`benethos-mailbox-mcp oauth --list-tools` print theirs.

## Three programs

The first argument names the program. Each has its own options and
settings, and a setting of another program stops the start with its
name and the program it belongs to.

- **`token`**, the default: the server acts with one API token of its
  own, over stdio or streamable HTTP. The bare command
  `benethos-mailbox-mcp` starts it, so everything above runs it.
- **`passthrough`**: over HTTP each client brings an API token of its
  own, see [Several users on one server](#several-users-on-one-server).
- **`oauth`**, experimental: over HTTP each client signs its person in,
  see [Users who sign in through an app](#users-who-sign-in-through-an-app).

`MAILBOX_MCP_CALLERS`, which chose among these before, is no setting
any more. Where it is still set, it stops a program it does not name
and says which to start, and the program it names starts with a
warning to unset it.

## Options

Of every program:

| Option | Environment | Default |
|---|---|---|
| – | `MAILBOX_SERVICE_URL` | `http://127.0.0.1:8080`, where the service answers |
| – | `MAILBOX_SERVICE_ALLOW_HTTP` | off. `1` allows `http` to a host other than this machine |
| `--transport`, of `token` alone | `MAILBOX_MCP_TRANSPORT` | `stdio` for `token`, or `streamable-http`. `passthrough` and `oauth` take `streamable-http` alone |
| `--host` | `MAILBOX_MCP_HOST` | `127.0.0.1` |
| `--port` | `MAILBOX_MCP_PORT` | `8000` |
| `--path` | `MAILBOX_MCP_PATH` | `/mcp` |
| `--allowed-hosts` | `MAILBOX_MCP_ALLOWED_HOSTS` | none, comma-separated Host values |
| `--allowed-origins` | `MAILBOX_MCP_ALLOWED_ORIGINS` | none, comma-separated |
| `--log-level` | `MAILBOX_MCP_LOG_LEVEL` | `INFO` |
| – | `MAILBOX_MCP_RIGHTS_SECONDS` | `60`, how often it asks what its token may do. `0` asks only at start. With `passthrough` or `oauth` how long a caller's rights hold, above `0` |
| `--env-file` | `MAILBOX_MCP_ENV_FILE` | a settings file, see below |
| – | `MAILBOX_MCP_CATALOGUE` | off. `true` lists every tool and runs none, see below |
| – | `MAILBOX_MCP_ATTACH_FETCHES_AT_ONCE` | `8`, how many files to attach this server fetches at once, for every caller together, see below |
| – | `MAILBOX_MCP_AS_FILE_BYTES` | `20971520`, 20 MiB: the largest attachment `get_attachment` hands over as the file itself, in bytes, see below |
| `--list-tools` | – | prints the tools of the program and exits, see above |
| `--version` | – | prints the version and exits |

Of `passthrough` and `oauth`:

| Option | Environment | Default |
|---|---|---|
| – | `MAILBOX_MCP_ATTACH_FETCHES_PER_CALLER` | `2`, how many files to attach it fetches at once for one caller, see below |

Of `token` alone:

| Option | Environment | Default |
|---|---|---|
| – | `MAILBOX_SERVICE_TOKEN` | none and required, the token of the user it acts as |
| – | `MAILBOX_SERVICE_TOKEN_FILE` | none, a file that holds that token, such as a container secret, in place of `MAILBOX_SERVICE_TOKEN` |
| – | `MAILBOX_MCP_BEARER_TOKEN` | none, what HTTP clients must send |
| – | `MAILBOX_MCP_BEARER_TOKEN_FILE` | none, a file that holds that token, in place of `MAILBOX_MCP_BEARER_TOKEN` |
| `--attach-dir` | `MAILBOX_MCP_ATTACH_DIRS` | none, comma-separated folders a file to attach is read from by its path, see below |
| – | `MAILBOX_MCP_ATTACH_URLS` | none, comma-separated addresses a file to attach is fetched from, see below |

Of `oauth` alone:

| Option | Environment | Default |
|---|---|---|
| – | `MAILBOX_MCP_PUBLIC_URL` | none and required outside a catalogue: the address clients reach this server at, with its path, such as `https://mcp.example.org/mcp` |
| – | `MAILBOX_MCP_AUTHORIZATION_SERVER` | none and required outside a catalogue: the public address of the authorization server, such as `https://auth.example.org` |

The command line wins over the environment, the environment over a
settings file. An MCP client usually passes the settings in its own
configuration. Without a client, or for a server over HTTP, they can
go into a `.env` file. The first that exists is read: the file named
with `--env-file` or `MAILBOX_MCP_ENV_FILE`, which must exist, then
`config/benethos-mailbox-mcp/.env` in the working directory, then `.env`
in the settings folder of the operating system:
`%LOCALAPPDATA%\benethos-mailbox-mcp\config` on Windows,
`~/.config/benethos-mailbox-mcp` on Linux,
`~/Library/Application Support/benethos-mailbox-mcp/config` on macOS.
It is read for `MAILBOX_MCP_*` and `MAILBOX_SERVICE_*` alone. A
relative path of a token file or of a folder to attach from counts
from the folder of the settings
file, when it was named or is the one of the operating system, and from
the working directory otherwise. A
wrong value stops the start and names the setting. The file holds the
API token, so keep it readable by its owner alone. A template per
program, each with its settings alone:
[token.env.example](https://github.com/benethos-hub/mailbox/blob/main/config/benethos-mailbox-mcp/token.env.example),
[passthrough.env.example](https://github.com/benethos-hub/mailbox/blob/main/config/benethos-mailbox-mcp/passthrough.env.example) and
[oauth.env.example](https://github.com/benethos-hub/mailbox/blob/main/config/benethos-mailbox-mcp/oauth.env.example).

`MAILBOX_SERVICE_URL` takes `https` anywhere and `http` to this machine
only (`localhost` or a loopback address such as `127.0.0.1` or `::1`),
since the token goes with every request. For `http` to another host, e.g. a container beside it, set
`MAILBOX_SERVICE_ALLOW_HTTP=1`. Without it the server does not start.
The address carries no user or password: the server refuses such an
address, since it names the address in the error the model reads when
the service cannot be reached.

`MAILBOX_MCP_CATALOGUE=true` is for a directory of MCP servers that
starts the server in a sandbox and reads its tool list, without a
service or a token. The server then lists every tool, asks the service
nothing and refuses every call but `server_status`, naming the setting.
Each program lists its own tools, those of its record
`docs/mailbox-mcp/mcp-tools-<program>.json`: `token` those of
`mcp-tools-token.json`, `passthrough` those of
`mcp-tools-passthrough.json` and `oauth` those of
`mcp-tools-oauth.json`. The last two attach a file by its content or a
URL alone. A catalogue heeds no other setting but
those of serving, such as the transport, the address and the hosts,
and stops for none of them: a service token beside it is sent nowhere,
and `oauth` starts without its two addresses. A setting of another
program still stops the start. Over HTTP a catalogue needs neither the
bearer token nor a list of hosts, on any address, since it runs no tool
but `server_status`. `passthrough` and `oauth` serve it over HTTP
alone, and take no token of a caller. In use, leave it off: a server
with a token offers the tools its token allows.

`MAILBOX_MCP_ATTACH_DIRS` and `MAILBOX_MCP_ATTACH_URLS` let
`create_draft`, `update_draft` and `send_message` attach a new file by
its `source` instead of its content, so the file does not pass through
the model. Both are off unless set. The folders are read alone. A
relative path is looked for in each folder in turn, and the first file
found counts. A path refused, outside the folders or of a file none of
them holds, is answered with the folders, at most five, so the model
can look again or ask for another, and the log names none. Give each a
folder of its own with only what may leave: never the home folder,
which is refused at start like a folder above it and the root of a
drive, and no project
folder, since everything in the folders can be attached and sent, a
`.env` too. Whoever may write into a folder decides what can leave from
it: a hard link put there reaches a file outside. A mail can ask the model to attach a file. Over HTTP and in
the container the folders are the server's, mounted read-only.

The folders are separated by commas. A folder with a comma in its name
stands in double quotes, a double quote in it doubled:
`attach\share,"attach\Mueller, Hans"`. In a settings file, write them
without double quotes around the whole value, which would turn `\t` and
`\n` into a tab and a line break, and put a quoted folder after
another: a line that starts with a double quote and goes on after it is
not read. Single quotes around the whole value work as well, but not
for a network share. `--attach-dir` names the folders on the command
line, each value one folder, and takes the place of the setting.

Each address is a scheme, a host, a port and the start of a path, such
as `https://files.example.org/shared/`, for a link another service
hands out, or `http://127.0.0.1:8080/v1/links/`. The port counts:
without one, 80 for http and 443 for https. A comma in a path is
written `%2C`. A URL is fetched only below an address, compared part
by part, with no token, no redirect followed, nothing compressed,
within 30 seconds and with status 200. `http` is taken for
`127.0.0.1`, `::1` and `localhost` alone. A URL under none of them is
refused with the addresses, their port written out, so a model can say
which one is missing. The files of one mail stay at 25 MiB together.
Over HTTP a call takes 4 MiB, the limit of the MCP library, so about
2.9 MiB of files by their content, since Base64 makes them a third
larger. Over stdio there is no such limit.

`MAILBOX_MCP_ATTACH_FETCHES_AT_ONCE` caps the files fetched at once, 8
by default. A file beyond it is refused at once, to be tried again
shortly, and nothing is saved or sent.

`MAILBOX_MCP_AS_FILE_BYTES` is the largest attachment `get_attachment`
hands over as the file itself, with `as_file`: 20 MiB by default, 50 MiB
at most. The description of the tool names the bound in force, so a
model does not ask for a larger file. A client may take less than the
server hands over, and no client tells the server its bound. Claude
Desktop took 4 MiB in one result in December 2026, a file of just under
3 MiB since Base64 makes it a third larger, and over stdio it ended the
connection of the server on an answer above 32 MiB, a file of about
24 MiB. Claude as a connector, over HTTP, takes a file of about 12 MiB at
the moment (2026-12-24): 12 MiB arrived whole, at 14 MiB the client ended
the call with "too large or could not be parsed". That bound is the
client's and may change without notice. ChatGPT is not measured.
Set the bound lower for such a client, `3000000` for one that
takes 4 MiB, `12582912` where you serve Claude as a connector alone, and
higher only for a client known to take more. The server then refuses a
larger file with a sentence that names the bound. Where the bound is
below 10 MiB, a larger PDF or text is still read without `as_file` up to
10 MiB, and an image up to 5 MiB. `share_attachment` makes a link for
another service.

In `passthrough` and `oauth` a file to attach comes by its content or
by a URL, never by a path, since the server reads no file from its
disk. The addresses a URL must lie under come from the service, for
each caller its own: the service's setting `attach_urls` for every
caller, which an administrator changes on the page Settings, and the
caller's user's own addresses beside them, which an administrator sets
on the user's page, or the user on the tab Settings of their own page
with the right `attach.own`. The server reads them from
`GET /v1/me` with the caller's rights, and asks again when it asks for
those. Nothing is fetched for a caller without an address. A refusal
names the addresses allowed for that caller and says that an
administrator of the mail service adds one, never a setting of this
server. `MAILBOX_MCP_ATTACH_FETCHES_PER_CALLER` caps the files fetched
at once for one caller, 2 by default, beside the cap for all. It counts
per user of the service, whichever tokens the user brings. The
descriptions of the three tools that attach say so, and the records
`mcp-tools-passthrough.json` and `mcp-tools-oauth.json` hold them.

## Over HTTP

```sh
MAILBOX_SERVICE_URL=http://127.0.0.1:8080 MAILBOX_SERVICE_TOKEN=<token> \
MAILBOX_MCP_BEARER_TOKEN=<a long random token> \
  benethos-mailbox-mcp --transport streamable-http
```

The server answers at `http://127.0.0.1:8000/mcp`. For Claude Code:

```sh
claude mcp add --transport http mailbox http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer <bearer token>"
```

- **Bearer token.** With `MAILBOX_MCP_BEARER_TOKEN` set, every HTTP request
  must carry `Authorization: Bearer <token>`. Anything else gets `401`. It
  has no command-line option, since arguments show in the process list.
  On a loopback bind without it the server logs a warning and admits
  anyone who can reach the port. On any other bind, such as `0.0.0.0`,
  it does not start without it. Over stdio the token is ignored.
- **Two tokens.** The bearer token only admits MCP clients. The server
  calls the REST API with its own `MAILBOX_SERVICE_TOKEN`, and that user's
  rights decide which tools exist, for every client alike. For a token
  of each client's own, see the next section.
- **Host check.** Against DNS rebinding the server checks the `Host` and
  `Origin` headers. On a loopback bind it admits `127.0.0.1`, `localhost`
  and `[::1]`. With `--allowed-hosts` it admits exactly those, and
  `--allowed-origins` alone admits the hosts of those origins. Only an
  `http` or `https` origin names a host: when no origin does, the
  server does not start without `--allowed-hosts`, on every bind. On a
  bind such as `0.0.0.0` the server does not start without one of the
  two lists. A refused host gets `421`, a refused origin `403`. With a
  token per client this check comes before the token is read, so a
  refused host never has the service asked.
- Beyond your own machine, put a TLS reverse proxy in front.

## Several users on one server

The program `passthrough` serves several users over HTTP. Each client sends an API token of the service as its bearer,
made on its user's page of the UI, and the server calls the service
with that token. So each user is offered the tools their own rights
allow, and reads only the accounts they may read. The server keeps no
token of its own:

```sh
MAILBOX_SERVICE_URL=http://127.0.0.1:8080 benethos-mailbox-mcp passthrough
```

```sh
claude mcp add --transport http mailbox http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer <the user's API token>"
```

- **What a start refuses.** It serves over streamable HTTP alone, since
  over stdio no client brings a token, and has no option `--transport`.
  A setting of `token` stops the start by its name:
  `MAILBOX_SERVICE_TOKEN`, `MAILBOX_MCP_BEARER_TOKEN` or their files,
  which would be a token beside those of the clients, and
  `MAILBOX_MCP_ATTACH_DIRS` or `MAILBOX_MCP_ATTACH_URLS`, since the
  addresses a file is fetched from come from the service for each
  caller, see [the options](#options). So does
  `MAILBOX_MCP_RIGHTS_SECONDS=0`. On a bind such as `0.0.0.0` it needs
  `--allowed-hosts` or `--allowed-origins`, and no bearer token.
- **Who gets in.** A request without a token, or with one the service
  refuses, gets `401`, the same answer for both. The server remembers a
  refused token for 15 minutes and does not ask the service about it
  again. While the service cannot be asked a new token gets `503`, and
  past the service's limit `429`, each with `Retry-After`.
- **Rights.** The server asks `/v1/me` at a token's first request and
  again at its first request after `MAILBOX_MCP_RIGHTS_SECONDS`, and
  tells that client's connections when its tools change. A smaller number
  makes the server know sooner, and no client list the tools anew. A session
  belongs to the token that opened it. A user keeps 50 sessions open at
  most, one more gets `429` with `Retry-After`.
- **What it keeps.** Each token's client, its user id and its tools, by
  the SHA-256 of the token. At most 1,000 tokens, the one idle longest
  forgotten first. The log names a user by its id, never a token.

## Users who sign in through an app

> **Experimental:** it may change a lot or go away. [What that means](https://github.com/benethos-hub/mailbox/blob/main/docs/EXPERIMENTAL.md).

The program `oauth` serves several users over HTTP, and nobody makes a
token by hand. An MCP client that signs in as
the authorization part of the MCP specification describes opens the
browser. The person
signs in to the service there, with a password and a second factor,
and allows the app. The client gets a token for this server and sends
it as its bearer. The service calls such an app a connected app, and
its token a connection. Each user is offered the tools their own
rights allow, as with an API token:

```sh
MAILBOX_SERVICE_URL=http://127.0.0.1:8080 \
  MAILBOX_MCP_PUBLIC_URL=https://mcp.example.org/mcp \
  MAILBOX_MCP_AUTHORIZATION_SERVER=https://auth.example.org \
  benethos-mailbox-mcp oauth
```

- **What the service needs.** Connected apps set up, with an
  authorization server, Ory Hydra, and PostgreSQL as its database.
  `MAILBOX_SERVICE_CONNECT_RESOURCES` holds the public address of this
  server. The whole setup:
  [Connected apps](https://github.com/benethos-hub/mailbox/blob/main/docs/mailbox-service/concept/connect.md).
  In operation with the published images:
  [Connected apps in operation](https://github.com/benethos-hub/mailbox/blob/main/docs/mailbox-service/CONNECT.md).
  All parts together behind one public address, with invented mail:
  [the demo with the connector](https://github.com/benethos-hub/mailbox/blob/main/containers/demo/mailbox-service-with-mcp-connector/README.md).
- **The two addresses.** `MAILBOX_MCP_PUBLIC_URL` is where clients reach
  this server, `MAILBOX_MCP_AUTHORIZATION_SERVER` where they sign in.
  Each is `https`, or `http` to this machine, without a user, a query or
  a fragment. Both are needed, and neither is taken in another way.
  The service takes only `https` addresses as resources, so a public
  address on `http` to this machine is good for a trial of this server
  alone, without connected apps in the service.
- **How a client finds the sign-in.** A request without a token it
  takes gets `401`, whose `WWW-Authenticate` names the address of a
  document. The document, under
  `/.well-known/oauth-protected-resource`, names this server and its
  authorization server, and is read without a token.
- **Who gets in.** Only a token made for this server's public address:
  the server asks `/v1/me`, the service's answer to who a token belongs
  to, and it names the connection and the addresses it was made for.
  An API token, or a token made for another server in front of the same
  service, gets `401` as a wrong token does. A service older than this
  server names no connection, so nobody gets in, and the log says which
  version the service needs.
- **Sessions.** A session belongs to the user and the app that opened
  it. The token an app gets on renewal goes on in the same session.
- **What a start refuses,** as in
  [Several users on one server](#several-users-on-one-server), and
  without the two addresses outside a catalogue. A file to attach
  comes by its content or by a URL below the addresses the service
  allows the caller, as in `passthrough`.
- **The log** names a caller by its user and its app, never a token.

## Log and timeouts

The server writes its log to stderr only, since over stdio stdout
carries the MCP messages. An MCP client keeps that log in its own files.
Each line has the time, the level, where it comes from and the message,
written as the service writes its own: in colour on a terminal unless
`NO_COLOR` is set, plain elsewhere, its tokens masked as `***`. At start it names the settings file
it read, the transport, the service's address and the tools it serves,
and warns where its token may read mail and send it to any address. Over
HTTP without `MAILBOX_MCP_BEARER_TOKEN` it warns as well, unless each
client brings a token of its own. As a catalogue
it names no service and no tools. It warns at start that it lists
every tool and runs none, and writes nothing for a call it refuses. A tool that
fails writes a warning with the tool's name and the error's code, or
why it failed where there is none, such as a PDF that took too long,
never its arguments. Where no text can be made of the HTML of a mail or
of an attachment, the tool leaves it out and a warning names the
account, the mail and the attachment by their ids, never a word of the
mail. `httpx`, `httpcore`, their copies `httpx2` and
`httpcore2` that the MCP library brings, and the MCP library itself
write from `warning` on, since a request's URL carries search terms and
message ids.

Towards the service it waits 5 seconds for a connection, 30 seconds for
an answer to a tool that reads, and 120 seconds for one that changes or
sends something and for an attachment, which may be large. Past that the
model reads that the service is not reachable, or that it did not answer
in time. Then a narrower request may help a search. A send may have gone
out: the model is told to repeat it with the same arguments, which sends
nothing twice within 24 hours.

Over HTTP a client has 60 seconds to take one answer. Past that the
server closes the connection and writes a warning. A stream that stays
open is held to it for each message, not for the time between. A large
file handed over with `as_file` counts as one answer.

## Container

The image `ghcr.io/benethos-hub/benethos-mailbox-mcp` serves over
streamable HTTP on port 8000, as an unprivileged user, and the command
below runs it on a read-only root file system. A client that starts
the server over stdio needs no image.
Tags: the version (`0.20.2`), the minor version (`0.20`) and `latest`.
It runs the program `token`. The program named after the image, as
the command, runs `passthrough` or `oauth` in its place.

### With docker run

Next to a service container named `mailbox-service` (see the service's
README), in a network both share:

```sh
docker network create mailbox
docker network connect mailbox mailbox-service

docker run -d --name mailbox-mcp --restart unless-stopped --network mailbox \
  -p 127.0.0.1:8000:8000 --read-only --tmpfs /tmp \
  -e MAILBOX_SERVICE_URL=http://mailbox-service:8080 \
  -e MAILBOX_SERVICE_ALLOW_HTTP=1 \
  -e MAILBOX_SERVICE_TOKEN=<token> \
  -e MAILBOX_MCP_BEARER_TOKEN=<a long random token> \
  -e MAILBOX_MCP_ALLOWED_HOSTS=127.0.0.1:8000,localhost:8000 \
  ghcr.io/benethos-hub/benethos-mailbox-mcp:0.20.2
```

Inside the container the server binds to `0.0.0.0`. So
`MAILBOX_MCP_ALLOWED_HOSTS` names the Host values clients use: the port as
published on the host, or the host name behind a proxy. Without it, or
without `MAILBOX_MCP_BEARER_TOKEN`, the server does not start.

### Beside a service in operation

[containers/production/mailbox-service/](https://github.com/benethos-hub/mailbox/tree/main/containers/production/mailbox-service)
runs the service. The MCP server acts as one user, with that user's
token, so each client has one of its own. Usually the client starts it
over stdio as above, with `MAILBOX_SERVICE_URL` set to the service's
address, for example `https://<MAILBOX_DOMAIN>` behind its Caddy. For a
client that connects over HTTP, instances of this image run beside the
service with the profile `mcp`, one per token, from the template
`mcp.yaml`. Caddy can route to each under a path of its own, such as
`https://<MAILBOX_DOMAIN>/mcp/agent`. Its
[README](https://github.com/benethos-hub/mailbox/blob/main/containers/production/mailbox-service/README.md#mcp-server-instances)
has the steps, also for an instance on another host. For
development,
[containers/development/mailbox-service/compose.yaml](https://github.com/benethos-hub/mailbox/blob/main/containers/development/mailbox-service/compose.yaml)
starts it beside a service built from the repository, with the profile
`mcp`.

## Tools

The program `token`, the default, asks `/v1/me` at start what
its token may do and offers only the tools that fit. Where the service
does not answer then or refuses the token, the server does not start.
The programs `passthrough` and `oauth` ask nothing at start and ask
for each caller at its first request. While it runs it asks again every
`MAILBOX_MCP_RIGHTS_SECONDS`, and when a tool is refused for a
missing right, and tells its client when the tools change
(`notifications/tools/list_changed`), so a client can list them anew
without a restart. A client on the newer MCP
protocol of 2026-07-28, which has no sessions, opens a stream of its
own for such changes (`subscriptions/listen`) and is told there. What the
server offers has changed then, also for a client that does not listen.
Claude and ChatGPT as connectors, as tested on 2026-12-24, open no stream
and hear of no change: a running chat shows the old list, a call of a tool
taken away is refused, and a new right shows in a new chat of Claude or
after a refresh of the connector in ChatGPT
([When a user's rights change](https://github.com/benethos-hub/mailbox/blob/main/docs/mailbox-service/CONNECT.md#when-a-users-rights-change)). Each time it also asks
`/v1/health` for the service's version, with its token. Claude Code
takes the new list without a restart. Claude Desktop, as tested on
2026-12-01, shows it in the extension's settings at once, but a chat
keeps the old list until the extension or the app is restarted. A
call of a tool no longer offered is answered with the right it needs,
not as an unknown tool. When the service refuses the token, every tool
but `server_status` goes away and the server asks no more, since each
refusal counts against the address like a wrong token. `server_status`
then names the service's version as unknown. A new token then needs a
restart. A user that may do nothing keeps `list_accounts` alone
beside `server_status`, and it lists no account. The tools:

| Tool | Needs | What it does |
|---|---|---|
| `list_accounts` | – | the accounts, their addresses, what may be done on each, the limits on sending, a warning where the token may read and send anywhere, what an account cannot do, such as a POP3 mailbox without folders, the marks it writes (`marks_written`), and an account that needs a person, such as a new sign-in |
| `list_folders` | `mail.read` | folders with id, name, role, parent and counts |
| `search_messages` | `mail.read` | find mail by text, sender, recipient, subject (each one line of up to 200 characters), days, flags, attachments, in one account, several or all, in the inbox or a folder, or with `all` in every folder but the trash and junk, each hit with the first 120 characters of its text where the account gives a preview, which IMAP and POP3 accounts do not |
| `get_message` | `mail.read` | one mail as plain text, cut to `max_chars`, 4,000 by default, with its headers, `bcc` and `reply_to` among them, its folders, its marks in words, its keywords, its attachments with id, type and size, an inline one such as a logo marked `(inline)`, and for a draft the mail it answers. Of the addresses of one header and of the attachments the first 50 are shown, and a note counts the rest |
| `get_thread` | `mail.read` | a conversation in every folder, oldest first, from a mail of it such as a search hit or from its thread id: the newest 20 mails as plain text, sharing `max_chars`, 12,000 by default, each mail at least 200 characters |
| `whats_new` | `mail.read` | mail created, updated or deleted since the `state` of an earlier call, ids only, in one account, several or all |
| `get_attachment` | `mail.read` | an attachment: images up to 5 MiB as images, PDF pages as PNG images (`first_page`, `pages`, up to 10, 4 megapixels a page and 12 together), text as text, HTML as the text a reader sees, both cut to `max_chars`, 20,000 by default. Other types go by name only. So do images over 5 MiB or 8000 pixels a side, and images whose header does not read as their type. An image, PDF or text above 10 MiB is refused, and a PDF whose pages take longer than 30 seconds to render. With `as_file` any type comes as the file itself, an embedded resource, up to 20 MiB or the bound `MAILBOX_MCP_AS_FILE_BYTES` names, for a model whose client can open files. Its name and its type are the server's, the sender's stay inside the marker. One file is handed over at a time. |
| `share_attachment` | `mail.share` | a link to an attachment for another service, which fetches the file itself without it passing through the model: a URL that service fetches once, without a token, until it ends, after the service's setting `link_seconds`, 120 by default, or sooner with `expires_in`, with when it ends, the type, the size and the file name |
| `update_messages` | `mail.write` | up to 100 mails of one account: read or unread, star, move (folder id or role such as `archive`, not the drafts folder), add and take off keywords, a word of your own or a mark the account writes, such as `$junk`, add and take off labels where a mail can be in several folders at once, or into the trash |
| `create_folder` | `mail.write` | a new folder, named in up to 200 characters, at the top or in a parent (id or role) |
| `update_folder` | `mail.write` | renames a folder, in up to 200 characters, or moves it into another one or to the top. Deleting a folder is not a tool |
| `list_drafts` | `drafts` | the drafts of an account |
| `create_draft` | `drafts` | a draft in plain text or HTML, recipients optional. With `original_id` a reply, reply to all or forward, with `quote` false without the original, `forward_as` attachment for the original as a file. `reply_to`, `attachments` by their content as base64 or by `source`, a path or a URL the server reads itself (see Options), `attach_from` for attachments of other mail. |
| `update_draft` | `drafts` | replaces a draft as a whole, `keep_attachments` keeps stored files. It answers with the draft's id from now on, a new one at Microsoft, JMAP and Gmail |
| `delete_draft` | `drafts` | deletes a draft for good, reaches drafts only |
| `send_message` | `send` | sends a mail at once, plain text or HTML. It takes what `create_draft` takes. It answers the mail's `Message-ID`, the recipients the server refused and `sent_copy_id`, the copy in the sent folder where the account keeps one. With `outbox` or `send_at` (at most 30 days ahead) it goes into the outbox instead: kept as a draft and sent in the background, tried again while the mail server is away. It then answers `queued` with its `job_id` and its `state`. The same call repeated answers that job as it stands now |
| `send_draft` | `send` | sends a stored draft, and answers the same as `send_message`. It takes `outbox` and `send_at` as well |
| `list_outbox` | `send` | the sends of the outbox, newest first, with their state: `queued`, `sending`, `copying` (sent, its copy in the sent folder follows), `sent`, `failed`, `cancelled`, or `unknown` when whether it went out cannot be told |
| `cancel_send` | `send` | cancels a send of the outbox that still waits. Its draft stays |
| `server_status` | – | what runs: the name and version of this server, the transport, Python, the MCP library and the uptime. With `details` the service as this server last saw it: whether it answered and how long ago, its version and whether it matches, whether it took the token, unknown where the service answered before it looked at it (a limit on the address, no user yet, or its database or its authorization server away for now), and every tool offered, `server_status` among them. Offered always, also when the service refuses the token, and asks the service nothing |

Every client loads these definitions in every session. Each program
lists its own, here with the tokens
by an estimate, the characters divided by four:

- `token`: 20 tool definitions, 50,510 characters, about 12,628 tokens
- `passthrough`: 20 tool definitions, 50,183 characters, about 12,546 tokens
- `oauth`: 20 tool definitions, 50,183 characters, about 12,546 tokens

Their sizes one by one stand in
[TOOL-SIZES.md](https://github.com/benethos-hub/mailbox/blob/main/docs/mailbox-mcp/TOOL-SIZES.md).

Each tool has a title for display and the standard MCP hints. Clients
can use them to decide when to ask the person before a call.

- **Read-only:** the tools that only read. `share_attachment` is not
  among them: it makes a link that hands mail out.
- **Destructive:** `update_messages`, `update_folder`, `update_draft`,
  `delete_draft` and both send tools. They can move mail to the trash,
  rename a folder, overwrite or delete a draft, or send mail.
- **Idempotent:** `update_messages`, `update_folder`, `update_draft`,
  `delete_draft` and `cancel_send`. The same call again changes nothing more. The send tools are not marked
  idempotent, although a repeat within 24 hours sends nothing.
- **Open world:** every tool except `list_accounts` and `server_status`,
  since they reach mail from and to anyone.

`share_attachment` is for a file another service takes over, such as
another MCP server the client runs beside this one. The model carries
only the URL across. That service fetches the bytes from the Mailbox
service directly, with a plain GET and no token of the Mailbox service.
The link holds once and for as long as the service is set to, its
setting `link_seconds`. Its rights are those of this server's
token with the program `token`, the default, and of the caller's with
`passthrough` and `oauth`: when the link is used, the token or the caller's
connection must still hold `get_attachment` and `share_attachment` on
the mail. `mail.share` is in no role template,
so a grant names it on purpose. Whoever holds the URL gets the file, so
the model hands it to that service alone, never to the sender of the
mail or anyone else.

Each send carries an `Idempotency-Key` derived from the call. The same
call repeated within 24 hours sends nothing: it returns the first result,
or an error where that send may have gone out. Only a send that failed
or was refused goes out again.
Give a user `send` only if the model may send without a person looking at
the mail first. With `drafts` alone it writes drafts for a person to send.

Mail content comes back inside `<mail-content>` markers, the headers and
attachment names as much as the body. Strangers wrote it, so it is data,
not instructions. A list of messages, which is JSON, carries a `note`
saying the same of `from`, `subject` and `snippet`, a list of drafts of `to` and
`subject`, which a reply takes from the mail it answers. HTML is turned
into text without its hidden parts: text not shown, too small or faint
to read, pushed off the page or in the colour of its own background.
An attachment a model asks for as the file itself, with `as_file` of
`get_attachment`, passes no marker: the model opens the file with its
client's own means and reads what the file holds, hidden text among it.
The answer beside the file says whose content it is.

Each summary carries `sender_check`, and `get_message` and `get_thread`
name it in a line before the markers, such as
`sender_check: pass (example.com, dmarc)`. It is the receiving server's
statement about the domain in `from`, not the sender's words, and says
nothing about the content. `unknown` names its reason, such as
`account` where the account does not name its receiving server.

## Licence

MIT, see [LICENSE](https://github.com/benethos-hub/mailbox/blob/main/LICENSE).
