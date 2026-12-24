# Concept of the MCP server

The MCP server, `mailbox-mcp`: section 8 of the
[concept](../mailbox-service/CONCEPT.md), which holds the overview and
every other section. Its client, section 8.2, is in
[mailbox-client](../mailbox-client/CONCEPT.md).

## 8. MCP server

Its own package, `mailbox-mcp` (`benethos-mailbox-mcp` on PyPI), in the same uv workspace
as the service (**decided 2026-09-24**). It depends on `mcp` and the
Python client `mailbox-client` (8.2), `mailbox-common`, which it shares
with the service and through which it reads its settings, `pypdfium2`
for PDF pages, `httpx` to fetch a file to attach from a URL,
`typing-extensions` for the types of its answers, and
`uvicorn`, `starlette`, `anyio` and `pydantic`, which
`mcp` brings too. It never depends on the service package or a mail library,
so `uvx benethos-mailbox-mcp` stays small and the REST-only rule is
enforced by the dependency list itself. A test checks that no module
imports the service.

It calls the REST API through the client, with the
`MAILBOX_SERVICE_URL` and `MAILBOX_SERVICE_TOKEN` of its settings. The URL is `https`, or `http` to this machine only, since the token
goes with every request. `MAILBOX_SERVICE_ALLOW_HTTP=1` allows `http` to
another host, e.g. between containers (**decided 2026-09-27**). A URL
with a user or password is refused: the address is named in the error
when the service cannot be reached, which reaches the model. It runs over stdio or streamable HTTP. Over HTTP a bearer guard
admits clients with one shared token (`MAILBOX_MCP_BEARER_TOKEN`), which
is not passed on: the server acts as the user of its own API token, for
every client alike. Host and Origin are checked against DNS rebinding.
On an address other hosts reach, such as `0.0.0.0`, it does not start
without the bearer token and a list of allowed hosts or origins
(**decided 2026-11-10**). A catalogue starts without them, since it
runs no tool but `server_status`. The address is served with a slash at
its end and without one, behind the same checks, and no answer of any
program is a redirect to another form of a path: behind a proxy on
another machine it would name `http`. At
start it asks `/v1/health` for the service's version and `/v1/me` what
its user may do, and only those tools exist.
It asks again while it runs and tells its clients when they change
(7.5).

Three programs of one package choose who calls the service, named by
the first argument. `token`, the default and the bare command, is the
way above: one token of the server's own, for every client alike. Each
program has a settings class, a start and a settings template of its
own. A setting only another program has stops the start by its name
and the program it belongs to, never its value. A name under
`MAILBOX_MCP_` that no program has stays ignored, so a stale name stops
no installation. `MAILBOX_MCP_CALLERS`, which chose the way before,
stops a program it does not name and says which to start, and the
program it names starts with a warning to unset it. One image serves
the three, its command names the program, and the three read the same
`.env` (**decided 2026-12-21**). With `passthrough` one server serves
several users: each
client over HTTP brings an API token of the service as its bearer, and
the server calls the service with that token, so each caller is offered
the tools its own user's rights allow. The server keeps no token of its
own. It serves over streamable HTTP alone. A start is refused with
`MAILBOX_SERVICE_TOKEN` or `MAILBOX_MCP_BEARER_TOKEN` or their files,
with `MAILBOX_MCP_RIGHTS_SECONDS=0`, with folders or addresses of its
own to attach files from, and on an address other hosts reach without a list
of allowed hosts or origins. Each refusal names the settings, never a
value. Pass-through is a program of its own, and the rule of
2026-11-10 that the bearer token is not passed on holds for `token`.
It reads no file to attach from a folder (**decided 2026-12-18**), and
fetches one from the addresses the service allows each caller
(**decided 2026-12-21**, below).

A caller is kept by the SHA-256 of its token, never by the token, which
only its client of the REST API holds. It is asked for at `/v1/me` at its
first request, and again at its first request after
`MAILBOX_MCP_RIGHTS_SECONDS`, and its own connections are told when its
tools change. A client hears of it only on a stream it opened, which
Claude and ChatGPT as connectors do not (measured 2026-12-24,
[CONNECT.md](../mailbox-service/CONNECT.md#when-a-users-rights-change)).
A token without a bearer of printable ASCII up to 512
bytes, or one the service refuses, gets `401` alike. A refused token is
answered so for 15 minutes without asking, the window the service
counts failures in. The service's limit reaches the caller as `429`, a
service that cannot be asked as `503`, each with `Retry-After`. At most
1,000 callers and 10,000 refused tokens are kept, the one idle longest
forgotten first, but for one whose request still runs or whose rights
are asked for now. A caller without a request for an hour is forgotten
when the next one comes, since an app's renewed token is a new caller.
The open stream of a session is a request that still runs. At most 8
unknown tokens are asked for at once.
They are counted apart from the callers known, so a flood of unknown
tokens shuts none of these out: one due while 8 known ones are asked
for goes on with the rights it has.
An MCP session belongs to the caller that opened it, and another gets
`404`. A user keeps 50 sessions open at most, whichever tokens it
brings: the MCP library bounds those of the whole server alone, so one
caller could take them all. One more is answered `429` with
`Retry-After`. The cap on files fetched at once counts per user as
well. `server_status` tells each caller its own tools, itself among
them, and whether the service took its token, the rest is the
server's. A line of the log
names a caller by its user id, never by its token.

> **Experimental:** it may change a lot or go away. [What that means](../EXPERIMENTAL.md).

With `oauth` one server serves several users as well, and each client
signs its person in through the browser instead of bringing a token
made by hand. A fixed token, a token passed through and OAuth are the
three choices of an instance, one per instance, the fixed token the
default (**decided 2026-12-18**), since 2026-12-21 as the three
programs above. The client finds where to sign in from the
server itself. A `401` carries `WWW-Authenticate: Bearer
resource_metadata="..."`, with `error="invalid_token"` where a token was
presented (RFC 6750). The document at that address (RFC 9728) names
`MAILBOX_MCP_PUBLIC_URL` as the resource and
`MAILBOX_MCP_AUTHORIZATION_SERVER` as its authorization server, the
token in the header alone, and no scopes, since the rights are the
user's (7.9). It is served below `/.well-known/oauth-protected-resource`
with the path of the public address and at that address itself, the
two the MCP SDK's client asks, without a token, to `GET` and `OPTIONS`
alone, readable from any origin and kept for an hour. The client signs
in at the authorization server, where the service asks the person
(7.9), and brings the token it gets as its bearer. The server calls the
service with it as in pass-through, and lets it in only when `/v1/me`
names a connection whose addresses hold the public address, compared
as the service compares them: scheme and host without their case,
without the default port and a trailing slash. An API token, or the token of a connection
made for another MCP server in front of the same service, is refused
as a token the service refused, and in pass-through the token of a
connected app is refused alike. A service that takes a token and
names no connection may be older than this program: nobody gets in, and the
log says once which version it needs. Of an API token no service names
one, so the server asks the service's version with it first. A session belongs to the user and the
app that opened it, so the token the app gets on renewal goes on in it,
and a line of the log names both. The program refuses a start as
`passthrough` does, and without both addresses, each `https`, or `http`
to this machine, without a user, a query or a fragment. Both addresses
are settings of `oauth` alone, and another program refuses a start
with either.

Tools are hand-written, not generated from OpenAPI: generated tools mirror
every parameter and cost far more context than they give. Each tool but
`server_status` maps onto one or two `operationId`s.

| Tool | Access | REST |
|---|---|---|
| `list_accounts` | any token | `get_me` |
| `list_folders` | read | `list_folders` |
| `search_messages` | read | `list_all_messages` across accounts, or `list_messages` for one |
| `get_message` | read | `get_message`, body shortened, `max_chars` param |
| `get_thread` | read | `get_thread`, then `get_message` for the newest 20 mails: a conversation as text, from a mail of it or its thread id (6.3) |
| `get_attachment` | read | `get_attachment`: images as images, PDF pages as images, text types as text, other types by name only, and with `as_file` any type as the file itself |
| `share_attachment` | share | `share_attachment`: a link to an attachment for another service, which fetches the file itself (6.3) |
| `whats_new` | read | `list_all_changes` across accounts, or `list_changes` for one, the "what came in since" tool |
| `update_messages` | write | `batch_messages`: mark read, star, move (not into the drafts folder), archive, trash, add and take off keywords and labels |
| `create_folder` | write | `create_folder` |
| `update_folder` | write | `update_folder`: rename or move. Deleting a folder stays out of the tools |
| `list_drafts` | drafts | `list_drafts` |
| `create_draft` | drafts | `create_draft`, incl. reply / forward by reference, with or without the quote, a forward inline or as a file, `reply_to`, new files as base64 or by a path or URL the server reads itself, attachments of other mail |
| `update_draft` | drafts | `update_draft`, replaces the whole draft |
| `delete_draft` | drafts | `delete_draft` |
| `send_message` | send | `send_message`, with an idempotency key derived from the call. With `outbox` or `send_at` the client's `queue_message`, its key derived the same way |
| `send_draft` | send | `send_draft`, with an idempotency key derived from the call. With `outbox` or `send_at` the client's `queue_draft` |
| `list_outbox` | send | `list_outbox` |
| `cancel_send` | send | `cancel_send` |
| `server_status` | always | none: what the server knows, from its own calls of `get_health` and `get_me` |

**Decided 2026-09-24, attachments:** `get_attachment` hands images over
as images, the pages of a PDF as PNG images (a page range, a few pages at
a time), text types as text inside the foreign-content marker, and other
types by name, type and size only. An HTML attachment becomes text as an
HTML body does, its hidden parts left out. The conversion happens in the MCP
server. The API keeps handing out the attachment as it is. A PDF sent as
an embedded resource was refused by claude.ai in a test: it takes such a
blob for an image.

**Decided 2026-12-23, an attachment as the file itself:** with
`as_file`, `get_attachment` hands over an attachment of any type as it
is, as an embedded resource, up to 20 MiB. The model asks for it, for a
client that can open files. Without `as_file` the tool answers as
before, and a type it does not read comes by name, type and size only.
The name and the type
of the file are the server's: the attachment's id, a mark of its mail
and the ending of the sender's name where that is short and plain, an
image type only for an image a model takes, and `application/pdf` only
for bytes that start as a PDF. The sender's name and type stay inside
the foreign-content marker. No type is left out. One file is handed over
at a time. Over HTTP its turn lasts until the client took the answer,
over stdio until the tool answered. The next call waits up to 30 seconds
for its turn and is refused then, to be tried again shortly. With several
callers the turns go round by user, so one that asks for many files
keeps no other from its first. What a model reads in such a file passes
no marker and may
hold what no reader of the mail sees, so the answer says whose content
it is.

The bound follows what clients take, measured on 2026-12-23 with
Claude Desktop over stdio. It took 4 MiB in one result, a file of just
under 3 MiB since Base64 makes it a third larger, refused more and went
on. On an answer above 32 MiB, a file of about 24 MiB, it ended the
connection of the server. So the server hands over 20 MiB at most
unless told otherwise, and `MAILBOX_MCP_AS_FILE_BYTES` names another
bound, 50 MiB at most: lower for a client that takes less, higher only
for one known to take more. The description of the tool names the bound
in force, so a model that read a size in `get_message` does not ask for
a file the server would refuse. At the default of 20 MiB it also says
that some clients take only about 3 MiB. A server with a bound of its
own names that bound alone. A server cannot learn the bound of its client: no client
names it, and none tells the server of a result it threw away. The
Claude Desktop extension sets 3,000,000 bytes.

Over streamable HTTP Claude takes more. Measured on 2026-12-24 with the
program `oauth` and Claude as a connector, in Claude Desktop and in the
browser alike: files of 1, 3, 10 and 12 MiB arrived byte for byte. At 14,
15 and 20 MiB the server answered and the client ended the call with "too
large or could not be parsed". So Claude takes about 12 MiB at the moment,
a bound of the client that may change without notice. The default stays at
20 MiB. ChatGPT is not measured.

**Decided 2026-09-24:** sending a new mail and sending a draft are two
tools, `send_message` and `send_draft`. The model may create folders
(`create_folder`). Text from PDF attachments comes later.

**Decided 2026-09-25:** no policy file. The token's rights, its grants and
their constraints decide which tools exist. The idea waits in IDEAS.md.

**Decided 2026-11-09, the catalogue:** a directory such as Glama starts
the server in a sandbox without a service or a token and reads its tool
list there. For that, `MAILBOX_MCP_CATALOGUE=true` lists every tool and
runs none but `server_status`, which answers as usual. It is set only
where a directory builds the server, never by default: a server with a
token keeps to the token's rights unchanged.

**Decided 2026-12-21, the catalogue in every program:**
`MAILBOX_MCP_CATALOGUE` belongs to all three programs, and each lists
its own tools, `token` its record and `passthrough` and `oauth` the
record per caller. A catalogue runs `server_status` alone, builds no
client of the service, opens no door and serves no sign-in document,
and takes no token. `passthrough` and `oauth` serve it over HTTP alone.
Its other settings, but those of serving, are not heeded, and none of
them stops the start for standing beside it: `oauth` starts without
its two addresses, and a service token beside the token program's
catalogue no longer stops it. A bearer token still guards the token
program's catalogue over HTTP where one is set, origins that name no
host are still refused, and a setting of another program still stops
the start.

`benethos-mailbox-mcp <program> --list-tools` prints the tools as a
client of that program lists them, as JSON, without starting a server.
A record per program holds that list, `docs/mailbox-mcp/mcp-tools-token.json`,
`mcp-tools-passthrough.json` and `mcp-tools-oauth.json`, and a test holds
each to its program (decided 2026-12-21). `passthrough` and `oauth` list
the same tools today, a file to attach taken by its content or a URL
alone. Where they part one day, the diff of the two records shows it.

Principles:

- The **rights of the token** decide which tools exist (`/v1/me`).
  Whether the model may send or only draft is the operator's choice, both
  are supported equally (7.7).
- Mail content in tool output is marked as foreign content (7.7).
- A mail's `date` is its Date header. Where the time it was received
  falls on another day in UTC, a summary names that time as `received`
  and a mail's text as a line of ours before the marker, since the
  filters by day and the order go by it (UNIFORM 4.3).
- Descriptions under 700 characters that say what a tool does, when to
  use it and what limits it (the rules: the MCP server's CLAUDE.md),
  compact output (no headers the model does not need, bodies
  truncated, HTML converted to text).
- Every error surfaces as an MCP `ToolError` with the REST error message.

**Decided 2026-10-10, how a client finds it:** the MCP server is listed
in the official MCP Registry as `io.github.benethos-hub/benethos-mailbox-mcp`
with two packages (a third, the container image, since 2026-11-30,
below), the PyPI package started with `uvx` and a Claude
Desktop extension, `benethos-mailbox-mcp.mcpb`, which every release
carries. The extension pins the PyPI package of the same version and
Claude Desktop installs it with uv and Python of its own. Both ask for
`MAILBOX_SERVICE_TOKEN` alone, and take `MAILBOX_SERVICE_URL` (default
`http://127.0.0.1:8080`) and `MAILBOX_SERVICE_ALLOW_HTTP` if set, and
since 2026-12-01 `MAILBOX_MCP_ATTACH_DIRS` and `MAILBOX_MCP_ATTACH_URLS`
as optional settings. The container image of the entry names the
addresses alone: it runs read-only, and a folder needs a mount the
command does not hold. The
bearer token of the HTTP transport stays out, since a client starts the
server over stdio. The package
description is one sentence of at most 100 characters, the same on PyPI
and in the entry. The entry and the manifest of the extension live in
`.github/publish/`, each held by a test, and `publish.yml` builds the
extension after the PyPI upload and publishes the entry last.

The server names its icon in its server info, the same in every program
and over stdio: the 3D icon as a PNG of 64 by 64 pixels, inline as a
`data:` URI. `assets/build.py --icon` makes it from
`assets/brand/icon.svg`, and it ships in the package. A client that
shows icons can show it. On the protocol of 2026-07-28 the MCP library
puts the server info into the `_meta` of every result, the icon with
it, so each answer there is about 7.3 KB larger, a call of
`server_status` about 7.6 KB where its own text is some 100
characters. On the earlier revisions only the answer to `initialize`
carries it. [TOOL-SIZES.md](TOOL-SIZES.md#the-server-info-on-every-answer)
counts it.

**Decided 2026-11-30:** the container image is the entry's third
package, started by `docker run` over stdio, read-only, without
capabilities and with `host.docker.internal` named. In the container
127.0.0.1 is the container itself, so there `MAILBOX_SERVICE_URL` has no
default and is required: best an https address. A service on the same
machine is reached at `http://host.docker.internal:8080` with
`MAILBOX_SERVICE_ALLOW_HTTP`, and only where it listens on more than
127.0.0.1 (measured 2026-11-30 under Linux: a port on 127.0.0.1 alone
refuses the container). The image carries the label
`io.modelcontextprotocol.server.name`, and the entry is published once
the images are pushed.

**Decided 2026-12-01, a new file by its path or URL:** the tools that
write a mail take a new file by `source` in place of its content, a
path or a URL. The MCP server reads or fetches it itself, so the
content does not pass through the model, and the API, the client
package and the service stay as they are. Both ways are off unless
set: `MAILBOX_MCP_ATTACH_DIRS` names the folders a path is read from,
`MAILBOX_MCP_ATTACH_URLS` the addresses a URL must lie under. A folder
that is the root of a drive, the home folder or a folder above it is
refused at start.
Everything inside the folders may be attached, a file whose name starts
with a dot as well: the folders are the bound. A path that leads out by
`..` or a symbolic link is refused, but a hard link in a folder reaches
the file it names, so whoever may write into a folder decides what can
leave from it. A relative path is
looked for in each folder. An address names its host in full, without
wildcards, and http only for this machine. A file's type is the caller's, else the one the
ending of `filename` names, else `application/octet-stream`, never what
another server says of it.

**Decided 2026-12-01, several folders:** `MAILBOX_MCP_ATTACH_DIRS` takes
a list of folders and replaces the setting of one folder, which no
release held. The list is comma separated, as every list setting of the
project, the same on every system. A folder with a comma in its name
stands in double quotes, read by the rules of csv, and only double
quotes quote, since an apostrophe is part of many a name. A comma in an
address of `MAILBOX_MCP_ATTACH_URLS` is written `%2C` instead. A
relative path is looked for in each folder in turn, and the first file
found counts. The Claude Desktop extension picks the folders in one
field and hands them over as `--attach-dir`, one argument each, since
mcpb fills a field of several values into the arguments alone.

**Decided 2026-12-01, refusals that name what is allowed:** after a test
in Claude Desktop, where the model asked for a path it could not know
and guessed why a URL was refused, a refusal of a path names the
folders and a refusal of a URL the addresses, with the port written
out, at most five of either and the rest counted, and each names the
setting another one goes into. The folder was kept from the model
before. What that hid is the layout of the machine, a user's name in a
path, not a file: a model with file tools of its own can read a file
anyway, and one without them can do nothing with the folder but attach
from it, which it may. The path or URL given is never repeated, and the
log names the hosts files are fetched from, never a folder, a path or a
URL.

**Decided 2026-12-21, files to attach per caller:** in `passthrough`
and `oauth` a file to attach comes by its content or by `source` as a
URL. The server fetches it and hands it on through the API, as in
`token`, so it does not pass through the model. A path is refused: the
folders stay with `token`, which keeps its folders and addresses from
its environment. The addresses a URL must lie under come from the
service, a list of the installation kept by an administrator and a list
per user, kept by an administrator, or by the user with the right
`attach.own`, which no stricter check guards and few hold. `GET
/v1/me` names a caller's addresses, both lists together, so each caller
has its own, asked again with its rights. The lists name addresses,
never any public address, and an empty list fetches nothing. A cap on
the files fetched at once, one for the server and one per caller, both
settings of the MCP program read at its start, answers at once that the
caller tries again shortly. A refusal names no setting of the MCP
server, since a caller cannot change one: it names the caller's
addresses and the administrator of the mail service who adds one. Each
program's descriptions say how it takes a file, and each has a record
of its own. A file argument as some assistants hand over is a later
stage, after it is measured.

### 8.1 Operation

**Decided 2026-09-24:** two processes with different lifetimes.

```
 Claude Desktop / Claude Code          (spawns on demand, one per client)
   └─ benethos-mailbox-mcp          stdio, short-lived, stateless
          │ HTTP 127.0.0.1:8080, bearer token
 benethos-mailbox-service serve             permanent service
   ├─ REST API
   ├─ background worker (sync, IDLE, change feed, webhooks, outbox)
   └─ SQLite or PostgreSQL: accounts, credentials, id mapping, sync state
```

- **The MCP server runs on demand:** a client spawns it over stdio, and it
  ends with the client. Streamable HTTP stays available
  for clients that connect to a URL instead.
- **The REST server runs permanently.** As a container (compose, bound to
  the loopback address) or as a background service on the host (`serve`,
  started at login).

**Decided 2026-09-24, container:** the image is built by GitHub Actions for
`linux/amd64` and `linux/arm64` and pushed to the GitHub container
registry. The master key reaches the container as a file secret.
**Decided 2026-10-06:** `containers/images/` holds the image folders, and
each place they run in has a folder of its own beside it, with its own
`secrets/`: `production/`, `development/` (the name decided 2026-10-08),
which builds from the repository, and `test-mail-server/`, Stalwart for
tests. Since 0.11.0 `live/` holds the agents' mail server, service and
model gateway of their own, also with its own `secrets/`.
`test-database/` holds PostgreSQL for tests, and `pentest/` a security
test of the service, closed off, each with its own `secrets/`.
`test-authorization-server/` holds Ory Hydra for the live check of
connected apps, and `demo/` the service to try with invented mail,
alone and with the MCP server as a connector.

**Decided 2026-10-06, operation:** `containers/production/mailbox-service/` runs the
published images without a clone of the repository. `.env` names a fixed
version, and an update changes it. Its `compose.yaml` holds no MCP server:
it acts as one user with that user's token, so each client starts one
of its own, an instance per client, against the service's address.
The folder beside it,
[`containers/production/mailbox-service-with-mcp-connector/`](../../containers/production/mailbox-service-with-mcp-connector/README.md),
runs the MCP server's program `oauth` beside the service, for the
persons who sign in through an app.
With the profile `https`, Caddy stands in front, gets a
certificate from Let's Encrypt and is the one container that listens on
every address, on 80 and 443. The service believes the forwarded headers
of Caddy's fixed address alone. The first start is `setup.sh` there, or
the same steps by hand from its README. The project name stays
`benethos-mailbox`, so the volume of the compose file before stays.

**Decided 2026-10-06, MCP server instances and certificates:** for a
client that connects over HTTP, MCP server instances may run beside the
service, never by default. Each is a service of
`compose.override.yaml` that extends the template `mcp.yaml`, with the
profile `mcp`, one user's token and a bearer token of its own in
`secrets/mcp/`. A port on `127.0.0.1` serves a client on the host. A
route in Caddy, one file per instance in `caddy.d/` under a path of its
own, serves clients elsewhere. An instance may also run on another host
against the service's https address. No script adds instances, the
README has the steps. `MAILBOX_TLS` says where Caddy's certificate comes
from: `acme` (Let's Encrypt), `internal` (Caddy's CA) or `files` (one of
your own, e.g. a company CA), so Caddy also serves a network without
access from the internet. A certificate by DNS challenge, which needs a
Caddy image of its own, is left out.

Rules of the implementation (phase 3): the image holds the service package
and the common package only, installed from the lockfile, and runs as a non-root user on a
read-only root file system. Configuration comes from the environment, the
database from the volume `/data`. `keys generate` prints a new master key
for the secret file, and `keys init` then adds the data key. The compose
file publishes the port on `127.0.0.1` only. See the "Container" sections
of the package READMEs.

Why the REST server cannot be spawned per session like an MCP server:

1. **Background fetching.** New mail, the change feed, `whats_new` and
   webhooks need something that watches the mailboxes while no client is
   open: IMAP IDLE or polling, Gmail `history.list`, Graph delta queries.
2. **Connection limits.** Providers limit simultaneous IMAP connections per
   account. Every open Claude window spawns its own stdio process, so
   connections per process would multiply. One service owns one connection
   per account and all clients share it.
3. **Cost per login.** An IMAP login with TLS takes seconds. A permanent
   service logs in once and keeps the session.
4. **OAuth callbacks** for Gmail and Microsoft need a server that is
   listening when the browser redirects back.
5. **Shared state.** Id mapping, idempotency keys and sync state belong to
   one owner, not to several short-lived processes.

What the worker does and does not do: it keeps sync state, the id mapping
(4.1) and the change feed current.

**Decided 2026-09-24:** the worker watches the inbox of an IMAP account
over IDLE and polls the other folders, every 5 minutes by default,
configurable. A JMAP account is watched through the event source of its
server instead. A poll asks each folder for its state and reads only the
folders whose state changed. It does **not** mirror mailboxes. List, search
and get still go to the provider live, unless the local cache of open
question 5 is decided.

A Microsoft account keeps no id mapping. At the same interval the worker
asks each of its folders with a Graph delta query what changed since the
last pass. A message that left one folder and came into another moved.
One that is new to a folder counts as created when Graph dates its
creation after the last pass, else as updated. A message that arrives
while a pass runs may therefore count as updated.

A provider can forget the token of the last pass: Graph and Gmail after
a while, a JMAP server when it keeps no more changes. The folder is then
read whole, and the messages that arrived since the last pass count as
created: Graph dates each, Gmail and JMAP are asked for those received
since then. The rest is known already. What was deleted in the gap is
not reported.

**Without a network hop**, for live checks only: `live/common/service.py`
runs the service app in the script's own process and carries the
requests of the Python client into it through Starlette's test client.
The REST contract stays the same. The MCP server's tests mock the REST
API instead, and its live checks start a service as a process. None of
this is offered as a user mode, since it would put the service package
into the MCP installation.
