# <img src="assets/brand/icon.svg" alt="" height="36" align="absmiddle"> Mailbox

[![CI](https://github.com/benethos-hub/mailbox/actions/workflows/ci.yml/badge.svg)](https://github.com/benethos-hub/mailbox/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/benethos-hub/mailbox/badges/coverage.json&logo=githubactions&logoColor=white)](https://github.com/benethos-hub/mailbox/actions/workflows/ci.yml)
[![License](https://img.shields.io/github/license/benethos-hub/mailbox?logo=opensourceinitiative&logoColor=white)](https://github.com/benethos-hub/mailbox/blob/main/LICENSE)
[![Python](https://img.shields.io/pypi/pyversions/benethos-mailbox-service?logo=python&logoColor=white)](https://pypi.org/project/benethos-mailbox-service/)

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

Mailbox is the mail client for AI agents and automations. It is one REST
API for all your mailboxes, whichever provider they are at, with a Python
client for it, an MCP server and small AI agents on top. AI assistants
such as Claude, the agents and your own scripts and tools work with your
mail through one door you control.

> **Status: beta, version 0.20.0.** Usable with real accounts. A breaking
> change of the API or the configuration is announced in the changelog.
> Stored data is carried forward by migrations.

**Contents**

- [What it is for](#what-it-is-for)
  - [Working with an AI assistant in your mail](#working-with-an-ai-assistant-in-your-mail)
  - [More uses](#more-uses)
- [What it can do today](#what-it-can-do-today)
- [Experimental](#experimental)
- [Providers](#providers)
- [The five packages](#the-five-packages)
- [Tools](#tools)
- [Getting started](#getting-started)
- [Documentation](#documentation)
- [Development](#development)
- [Licence](#licence)

## What it is for

Most people and small companies have more than one mail account: a
personal address at GMX or web.de, a company mailbox at Microsoft 365, an
info@ address at some hoster, maybe a Gmail account. Each speaks its own
dialect: IMAP here, Microsoft Graph there. Every tool that wants to work
with mail has to learn all of them and has to be given the passwords.

Mailbox turns that around. It has five packages. `mailbox-service` runs on
your own machine or server and holds the connections to all accounts.
Everything else talks to that service only, through one REST API that
looks the same for every provider. `mailbox-client` is the Python
client of that API, for scripts and apps. `mailbox-mcp`, the MCP
server, builds on the client and opens the service to AI assistants
such as Claude. `mailbox-agents` are small AI agents that
work on a mailbox through the client, one narrow question each.
`mailbox-common` holds what the service, the MCP server and the agents
share. The service decides who may do what. A script, an app, an AI
assistant or an agent gets a token of its own. That token opens exactly the accounts and
operations it was given, nothing more.

<picture>
  <source srcset="assets/architecture/architecture-dark.png" media="(prefers-color-scheme: dark)">
  <img src="assets/architecture/architecture.png" alt="AI assistants reach mailbox-mcp over MCP, with a token or signed in by OAuth, scripts and apps use mailbox-client or call the REST API themselves, and mailbox-mcp and mailbox-agents build on mailbox-client. mailbox-client calls the REST API of mailbox-service, people use its configuration UI in the browser, and its signed webhooks report changes to your systems. mailbox-service, on your own server, connects to the mail accounts over IMAP and SMTP, Microsoft Graph, JMAP, POP3 and the Gmail API.">
</picture>

That makes a few things simple that are hard otherwise.

### Working with an AI assistant in your mail

Through the MCP server, Claude or another AI assistant works with every
account you gave it. A few requests it handles today:

- "What came in since last night?"
- "Move every invoice from Company XY to the folder Accounting."
- "Forward today's invoices to our tax advisor."
- "Show me all mail from Company XY between the 1st and the 15th of
  September."
- "Which mails with attachments came this week? Read the invoice and tell
  me the amount and the due date."
- "Sum up the mails about the offer and write a draft reply."
- "Mark last week's newsletters as read and move them to the archive."

Its rights decide whether it may send on its own or only leave drafts
for a person to send. A grant can also name the recipients it may write
to, such as the tax advisor's address alone, and how many mails it may
send a day. A mail to anyone else is refused. It can keep the assistant to
some folders, such as the invoices, and end after a week.

### More uses

- **Controlled access.** A bookkeeping tool reads the invoice folder of
  one account and nothing else. It may neither send nor delete, and it
  never sees a mail password, only its own token.
- **Automation across accounts.** A script files invoices, archives
  newsletters and forwards order confirmations. It works the same way for
  GMX, Microsoft 365 and your own mail server.
- **Sending with guard rails.** A newsletter job sends from info@, to a
  fixed list of recipients, at most a few times a day.
- **React instead of polling.** Signed webhooks tell your own system
  about new mail, a ticket tool or an internal dashboard for example.
- **Traceable.** Every send is recorded in the audit: by whom, with
  which token, to whom and when. So is every sign-in and every change
  to users, tokens, roles, accounts and webhooks.
- **One inbox for your own tools.** A dashboard or a small internal app
  lists, searches and answers mail from every account with one client.
- **Self-hosted.** The service stores the credentials encrypted. Mail
  goes straight from the provider to you, never through a third party's
  cloud.

## What it can do today

- **Accounts:** IMAP with SMTP for sending, set up from the address alone
  (autodiscovery), JMAP servers such as Fastmail and Stalwart, POP3
  for mailboxes without IMAP (the inbox only), Microsoft accounts
  (Outlook.com, Microsoft 365) over Microsoft Graph with OAuth sign-in,
  and Gmail over the Gmail API.
  Credentials are encrypted (AES-256-GCM) under a master key kept
  outside the database.
- **Reading:** folders, lists and search, one account or all at once,
  conversations across folders, messages as text and HTML, attachments,
  the raw source, and the receiving server's check of the sender's
  domain (`sender_check`). Message ids stay
  the same when a message moves, kept by a background sync. A link to an
  attachment lets another service fetch the file once, without a token.
- **Writing:** read state, stars and keywords, moving, deleting,
  folders, drafts, and sending with reply, reply to all and forward. A retried send is not sent twice
  (`Idempotency-Key`). A send may go through an outbox instead, now or
  at a time (`send_at`), sent in the background and tried again while
  the provider is away.
- **Changes:** a change feed names each message created, changed or
  deleted since a point you keep, in IMAP, JMAP, POP3, Microsoft and
  Gmail accounts, flags set in other mail clients included where the IMAP
  server offers CONDSTORE. Webhooks post the same events, signed, to a URL of your
  choice, a host in your local network included.
- **Users and rights:** users, roles and grants per account and per
  operation, down to folders, grants that expire, API tokens, limits on
  sending (allowed recipients, sends per day), an audit of every send
  and an audit of administration, and a second factor for the UI
  sign-in: an authenticator app or a passkey. An app a user connected
  through an authorization server is listed on the user's page and ended
  there, which is [experimental](#experimental).
- **MCP server:** reads, sorts, writes drafts, sends and tells what is
  new, over stdio or streamable HTTP, offering only the mail tools its
  token may use, `server_status` always, and following its rights while
  it runs. It hands an attachment over as the file itself, and attaches
  a file by its path, its content or a URL. It runs as one of three
  programs: `token` with one token for everything it serves,
  `passthrough` over HTTP, where each user brings a token of their own,
  and `oauth`, where an assistant such as Claude or ChatGPT is added by
  the server's address and its user signs in at the service, which is
  [experimental](#experimental). Mail content reaches the model marked
  as foreign text.
- **Agents:** small processes that count mail, mark invoices,
  inquiries and mail awaiting a reply, sum up what a mail says,
  categorize and file mail by sender, topic, recognizer or keyword, draft
  a forward by keyword, sent through the outbox only where a rule asks
  for it, and hand mail on to another agent over A2A. Each starts in
  `shadow`, and a model it asks has no
  tools: [packages/mailbox-agents](packages/mailbox-agents/README.md).
- **Configuration UI** in the browser under `/ui`: accounts, users,
  rights, tokens, reading and writing mail, the send audit, the outbox,
  webhooks, the settings of the service,
  the status of accounts and sync, the audit of administration, the
  service log.
- **Operation:** the database as a SQLite file or as a schema on a
  PostgreSQL server, moved from one to the other with `storage move`,
  settings changed while the service runs, on the page Settings or with
  `settings set`, encrypted backup and restore, container images, compose
  files for operation with HTTPS through Caddy and MCP server instances,
  a memory limit on each of their containers, and metrics for Prometheus
  at `GET /v1/metrics`, for a token with their right:
  [monitoring](containers/production/mailbox-service/README.md#monitoring-with-prometheus).

What comes next, and in which order, is in
[docs/ROADMAP.md](docs/ROADMAP.md).

## Experimental

Two features are experimental: built, tested and usable, and they may
change a lot or go away.

- **Connected apps:** an assistant such as Claude or ChatGPT is added by
  the address of the MCP server alone and signs in as a person, through
  an authorization server:
  [docs/mailbox-service/CONNECT.md](docs/mailbox-service/CONNECT.md) and
  [the demo with the connector](containers/demo/mailbox-service-with-mcp-connector/README.md).
- **The cockpit of the agents:** pages of what every agent did,
  read-only, started by hand:
  [packages/mailbox-agents](packages/mailbox-agents/README.md).

What that means, and where each is described:
[docs/EXPERIMENTAL.md](docs/EXPERIMENTAL.md).

## Providers

| Provider | Connected via | Credential | State |
|---|---|---|---|
| GMX, web.de, T-Online, Yahoo, AOL, iCloud, Posteo, mailbox.org, IONOS, Strato, own mail servers | IMAP + SMTP | app password | available |
| Microsoft 365, Outlook.com | Microsoft Graph | OAuth, through the project's app or your own ([setup](docs/mailbox-service/MICROSOFT.md)) | available |
| Proton Mail | IMAP + SMTP through Proton Mail Bridge | Bridge password | IMAP, not tested |
| Gmail / Google Workspace | Gmail API, or IMAP + SMTP | OAuth, with your own Google Cloud client ([setup](docs/mailbox-service/GOOGLE.md)), or an app password | available |
| Fastmail, Stalwart, other JMAP servers | JMAP | API token or password | available |
| legacy mailboxes without IMAP | POP3 + SMTP: the inbox only, no folders, no read state, no search | password | available |

Not supportable: Tuta, which offers no IMAP and no API. Details per
provider in [the concept, section 5.3](docs/mailbox-service/concept/providers.md#53-what-each-provider-offers).

## The five packages

| Package | What it is | Runs | Read more |
|---|---|---|---|
| `mailbox-service` | the service: REST API, configuration UI, users and rights, accounts, encrypted credentials, provider adapters, background sync | permanently | [packages/mailbox-service](packages/mailbox-service/README.md) |
| `mailbox-client` | the Python client of the REST API, async and sync | inside your own code | [packages/mailbox-client](packages/mailbox-client/README.md) |
| `mailbox-mcp` | the MCP server, on top of `mailbox-client` | per client over stdio, or as a server over HTTP | [packages/mailbox-mcp](packages/mailbox-mcp/README.md) |
| `mailbox-common` | what the service, the MCP server and the agents share | installed with them | [packages/mailbox-common](packages/mailbox-common/README.md) |
| `mailbox-agents` | small AI agents that sort and mark mail, on top of `mailbox-client` | a process per agent or instance | [packages/mailbox-agents](packages/mailbox-agents/README.md) |

A release publishes all five to PyPI under the same version, as
`benethos-mailbox-service`, `benethos-mailbox-client`,
`benethos-mailbox-mcp`, `benethos-mailbox-common` and
`benethos-mailbox-agents`, and the service, the MCP server and the
agents as container images on ghcr.io. The MCP server is listed in the official MCP
Registry as `io.github.benethos-hub/benethos-mailbox-mcp`, and every
release carries it as a Claude Desktop extension,
`benethos-mailbox-mcp.mcpb`. Each package has its own README. It
explains how to install, start and configure it, for the service and
the MCP server with the container image and the compose file.

> **The MCP server and the service must have the same version** to work
> together. Update both at once. The MCP server's tool `server_status`
> shows the service's version and whether it matches its own.

## Tools

The tools of the MCP server. Each is offered only to a token with the
right it needs. What each takes and answers, and the hints it carries
for clients: [packages/mailbox-mcp](packages/mailbox-mcp/README.md#tools).

| Tool | Needs | What it does |
|---|---|---|
| `list_accounts` | – | the accounts and what may be done on each |
| `list_folders` | `mail.read` | the folders of an account, with their roles and counts |
| `search_messages` | `mail.read` | finds mail in one account, several or all |
| `get_message` | `mail.read` | one mail as plain text, with its attachments listed |
| `get_thread` | `mail.read` | a conversation across folders |
| `whats_new` | `mail.read` | mail created, changed or deleted since an earlier call |
| `get_attachment` | `mail.read` | an attachment: images, PDF pages as images, text, or any type as the file itself |
| `share_attachment` | `mail.share` | a link another service fetches an attachment with, once |
| `update_messages` | `mail.write` | read state, star, move, keywords, labels, trash |
| `create_folder` | `mail.write` | a new folder |
| `update_folder` | `mail.write` | renames or moves a folder |
| `list_drafts` | `drafts` | the drafts of an account |
| `create_draft` | `drafts` | a draft, also as a reply or a forward |
| `update_draft` | `drafts` | replaces a draft |
| `delete_draft` | `drafts` | deletes a draft |
| `send_message` | `send` | sends a mail at once, or through the outbox |
| `send_draft` | `send` | sends a stored draft |
| `list_outbox` | `send` | the sends of the outbox and how they stand |
| `cancel_send` | `send` | cancels a send that still waits in the outbox |
| `server_status` | – | what runs, and whether the service answers |

## Getting started

1. Start the service and create the first user:
   [packages/mailbox-service](packages/mailbox-service/README.md#first-start).
2. Open `http://127.0.0.1:8080/ui`, sign in as `admin` with the
   one-time password, choose a password of your own and connect your
   accounts.
3. Give your scripts or your AI assistant a user with the rights they need
   and a token
   ([step by step](packages/mailbox-mcp/README.md#a-token-for-it)),
   and for an AI assistant, add the MCP server to it. Claude Desktop installs
   it as an extension from the release, other clients start it with
   `uvx`: [packages/mailbox-mcp](packages/mailbox-mcp/README.md).

To try it first with two mailboxes of invented mail and a mail server
of their own, from a clone with Docker:
[the demo](containers/demo/mailbox-service/README.md). The same with the
MCP server as a connector of an assistant, behind a public address,
which is [experimental](#experimental):
[the demo with the connector](containers/demo/mailbox-service-with-mcp-connector/README.md).

## Documentation

- [docs/README.md](docs/README.md): the documents of each package and of
  the repository
- [docs/mailbox-service/CONCEPT.md](docs/mailbox-service/CONCEPT.md): the design, the API, the security
  model
- [docs/ROADMAP.md](docs/ROADMAP.md): the phases and what is done
- [docs/mailbox-service/ARCHITECTURE.md](docs/mailbox-service/ARCHITECTURE.md): the layers, the modules
  and the rules for new code
- [docs/mailbox-service/LIMITS.md](docs/mailbox-service/LIMITS.md): every rate limit and how they work
  together
- [docs/mailbox-service/SIZING.md](docs/mailbox-service/SIZING.md): the memory a run measured, the limits
  of the containers and the alerts on memory
- [docs/mailbox-service/PERMISSIONS.md](docs/mailbox-service/PERMISSIONS.md): users, roles and rights
- [docs/mailbox-service/AUTHENTICATION.md](docs/mailbox-service/AUTHENTICATION.md): signing in to the
  configuration UI, the password and the second factor
- [docs/mailbox-service/LOGGING.md](docs/mailbox-service/LOGGING.md) and [docs/mailbox-service/AUDIT.md](docs/mailbox-service/AUDIT.md):
  the service log and the audit of administration
- [docs/mailbox-service/UI.md](docs/mailbox-service/UI.md): how the pages of the configuration UI look
  and behave
- [docs/mailbox-service/UNIFORM.md](docs/mailbox-service/UNIFORM.md): one way to operate every mailbox,
  whatever its provider
- [docs/REFACTORING.md](docs/REFACTORING.md): how the layout of the code
  came to be
- [docs/LIVE.md](docs/LIVE.md): the manual checks against the test
  accounts
- [docs/RELEASING.md](docs/RELEASING.md): the steps of a release
- [docs/IDEAS.md](docs/IDEAS.md): collected, not decided
- [docs/EXPERIMENTAL.md](docs/EXPERIMENTAL.md): the features that may
  change a lot or go away
- [docs/mailbox-service/MICROSOFT.md](docs/mailbox-service/MICROSOFT.md): connecting Microsoft accounts
- [docs/mailbox-service/GOOGLE.md](docs/mailbox-service/GOOGLE.md): connecting Gmail accounts, the
  Google client of your own
- [docs/mailbox-service/openapi.json](docs/mailbox-service/openapi.json): the API contract. A running
  service shows it at `/ui/docs` after the sign-in, and gives it to a
  token at `/v1/openapi.json`
- [docs/mailbox-agents/CONCEPT.md](docs/mailbox-agents/CONCEPT.md): the agents, what each one does and
  how they run
- [CHANGELOG.md](CHANGELOG.md)
- [SECURITY.md](SECURITY.md): how to report a vulnerability
- [containers/](containers/README.md): the Dockerfiles, and compose files
  for operation, for development, for the agents' live setup, for a
  test mail server, a test database and a test authorization server,
  for a security test and for two demos

## Development

One uv workspace, one lockfile, five distributions.

```
uv sync
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

The tests run offline. CI runs these checks too, most of them as the
organisation's reusable workflows. It also installs the packages on the
lowest versions their `pyproject.toml` allows and runs the tests there,
checks those versions and every version in `uv.lock` against OSV for
known vulnerabilities, and checks the brand assets in `assets/brand/`.
It installs the five built packages without the lockfile, runs the
storage against PostgreSQL, and builds and starts the three images.
Every one of these checks has to pass before a change reaches `main`.
A further job opens the configuration UI and the page `/ui/docs` in
Chrome, Firefox and WebKit and checks what only a browser shows: the
page of a sign-in with a code goes on by itself, no page breaks the
content security policy, passkeys sign in, times show in the browser's
zone and the pages fit a phone.

CodeQL reads the code and the workflows on every change and once a week,
hadolint the Dockerfiles on every change. Both file what they find under
Security, Code scanning. A merge does not wait for them. A further job
reads the alerts the service prints with Prometheus' own tool and runs
their tests. A merge does not wait for it either.

A separate workflow runs once a day and after each run of the publishing
workflow, and passes or stops nothing. It keeps one issue with what the
project pins and what is newer: packages, vulnerabilities, images, actions
and the JavaScript the service ships, for the UI and the page `/ui/docs`. A second issue opens when the newest
versions the ranges in `pyproject.toml` allow break the tests or
`tests/installed_check.py`, or when a published package no longer installs
or starts from PyPI. An install without the lockfile, such as `uvx` or
`pip install`, gets those versions. The service, the MCP server and the
agents hold their dependencies in patch windows, so a patch of one of
them and any release of a package beneath them can arrive on any day
without a release here. A new minor of a dependency they name cannot,
but for a few kept at a floor, since another package decides their
version or they are data: uvicorn, starlette, anyio and
typing-extensions in the MCP server, opentelemetry-api and
publicsuffixlist in the service.
That check sees neither a real mailbox nor the MCP server in
front of the real service.

Manual checks against real test accounts live in `live/` and are
described in [docs/LIVE.md](docs/LIVE.md). The working rules for this
repository are in [CLAUDE.md](CLAUDE.md).

## Licence

MIT, see [LICENSE](LICENSE).
