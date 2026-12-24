# Live checks

The manual checks in `live/`: what each one reads, sends, changes and
deletes. They are scripts, outside `testpaths`, and no test of the
suite reaches a mail server.

Each package has a folder of its own: `live/mailbox-service/` holds the
checks of the service, `live/mailbox-mcp/` those of the MCP server,
`live/mailbox-agents/` those of the agents. What the scripts of one
package share is in a folder beside them, `service_common/`,
`mcp_common/` and `agents_common/`, what all share in `live/common/`.
`live/pyproject.toml` installs `live/common/` into the development
environment, so `uv sync` once after a pull, then each script runs from
the repository root as `uv run python live/<package>/<name>.py`.

They run against **test accounts**: on an IMAP server of our own, the
Microsoft test account, the Gmail test account, and the test mail
server in a container. The server's address and the list of test
accounts are in `live/.env` (not versioned, template
`live/.env.example`). Only the accounts listed there count as confirmed
test accounts for golden rule 1 of [CLAUDE.md](../CLAUDE.md). The
checks of the agents run against a setup of their own
([below](#the-agents)), and so does the security test
([below](#the-security-test)).

| Check | Against | Writes |
|---|---|---|
| [`smoke.py`](#smokepy) | the test accounts | nothing |
| [`changes.py`](#changespy) | the two test accounts | mail, a folder, all deleted for good |
| [`register.py`](#registerpy) | a running service | the test accounts in that service |
| [`mark_read.py`](#mark_readpy) | one account of a running service | with `--apply` the unread messages of its inbox, or of the folders `--folder` names, marked read, with `--undo` unread again |
| [`mcp_stdio.py`](#mcp_stdiopy) | the test accounts, a service of its own | mail, a folder, drafts, all put back or deleted |
| [`mcp_http.py`](#mcp_httppy) | the test accounts, a service of its own | nothing |
| [`mcp_passthrough.py`](#mcp_passthroughpy) | the test accounts, a service of its own, a file server of its own on 127.0.0.1 | a draft in the first test account, deleted |
| [`mcp_oauth.py`](#mcp_oauthpy) | the test authorization server and the test database in containers, the test accounts, a file server of its own on 127.0.0.1 | a role with a schema, removed. A draft in the first test account, deleted. Two apps and their connections at the authorization server, kept until its `setup.sh` |
| [`mcp_production.py`](#mcp_productionpy) | the Docker host of `LIVE_DOCKER_SHELL`, the first two test accounts | the production folder with connected apps as a project of its own, its images built, the two accounts added through its API, an app and its connection in its Hydra. All removed at the end |
| [`ui.py`](#uipy) | the test accounts, a service of its own | mail, a folder, drafts, all removed |
| [`microsoft.py`](#microsoftpy) | the Microsoft test account | mail to the first test account, a folder and a reply draft, all deleted for good |
| [`gmail.py`](#gmailpy) | the Gmail test account | mail to and from the first test account, deleted for good, and the label of one keyword, kept |
| [`pop3.py`](#pop3py) | the test mail server in a container | one mail, deleted for good |
| [`jmap.py`](#jmappy) | the test mail server in a container | one mail, a folder and a draft, deleted for good |
| [`imap.py`](#imappy) | the test mail server in a container | one mail, a folder and a draft, deleted for good |
| [`postgres.py`](#postgrespy) | the test database and the test mail server in containers | two roles with a schema each, three mails, all removed |
| [`connect.py`](#connectpy) | the test authorization server and the test database in containers | a role with a schema, removed. Apps and their connections at the authorization server, kept until its `setup.sh`, but for the apps no connection of the run's user names: removed, also those of earlier runs |
| [`outbox.py`](#outboxpy) | the test mail server in a container, with `--bots` the first two test accounts | three mails sent through the outbox, two with `--bots`, and two drafts, deleted for good |

The checks that start a service as a process make its first user with
`users create-admin`, change the one-time password in the UI and make a
token there, as an operator would. `smoke.py`, `changes.py` and
`pop3.py` run the service in their own process, in memory, and store
nothing.

## `smoke.py`

`uv run python live/mailbox-service/smoke.py [--show] [--wrong-password]`

Read-only, the folder `all` among it, and the `sender_check` of the
newest message, without `--show` its result and reason only. It also
lists across all accounts and syncs each account once.

- `--show` prints the addresses of the test accounts, which are "account
  1" and so on without it, and the messages of the first page: sender,
  recipients, subject, attachment names and the start of the text.
- `--wrong-password` also tries one login with a wrong password, which
  the server may count against the account.

## `changes.py`

`uv run python live/mailbox-service/changes.py [--keep] [--show]`

Sends one test mail from the second test account to the first, flags
and moves it, replies, forwards and sends a draft back to the second,
checks that the mail and the reply are one thread in each account,
makes and removes a folder, deletes it all for good, and checks the
change feed and a webhook on a receiver at 127.0.0.1. It needs
`LIVE_IMAP_HOST` in `live/.env`.

With `--keep` every mail of the run stays, to look at in a mail client:
the test mail, the reply, the forward and the sent draft, each in the
inbox of one account and in the sent folder of the other. Delete them
by hand. The last line names the subject they share. With `--show` the
two accounts are named with their addresses.

## `register.py`

`MAILBOX_SERVICE_TOKEN=... uv run python live/mailbox-service/register.py [--url URL] [--count N] [--show]`

`uv run python live/mailbox-service/register.py --own-service [--count N] [--show]`

Adds the first two test accounts, or the first `N`, to a running
service over its API and checks them. An account the service has
already is only checked. Nothing in the mailboxes is written. With
`--own-service` it starts a service and database of its own and needs
no token. With `--show` the accounts are named with their addresses.

## `mark_read.py`

`uv run python live/mailbox-service/mark_read.py --env-file FILE [--folder FOLDER ...] [--apply --record FILE]`

`uv run python live/mailbox-service/mark_read.py --env-file FILE --undo FILE`

No check: a tool for one account of a running service. The env file
names `MAILBOX_SERVICE_URL`, `MAILBOX_SERVICE_TOKEN`, the token of a
user with `mail.write` on the account, and `MAILBOX_ACCOUNT_ID`, and
nothing of the shell is read for them. Without `--apply` it counts the
unread messages of the inbox and writes nothing. With `--apply` it writes their ids
to the file `--record` names, then marks them read, 100 in one
request. `--undo` with that file marks them unread again. `--folder`, an id or
a role, given once or more, names other folders in place of the inbox,
not with `--undo`. It prints counts
alone, and ends with exit code 1 when a message could not be marked. On an
account that is no test account it runs only on its owner's word.

## `mcp_stdio.py`

`uv run python live/mailbox-mcp/mcp_stdio.py`

Checks the MCP server over stdio against the test accounts, with a
service and database of its own.

- The read tools read the conversation of a search hit as well.
- A user whose grant names the inbox alone sees that folder alone and
  finds nothing in the archive.
- A user that may share gets a link to a PDF attachment, which a GET
  without a token fetches once, the bytes `get_attachment` answers, and
  a second GET answers `404`.
- `server_status` must name the service of its own version, both ways.
- A user loses `mail.share` and gets it back while its server runs,
  which must tell its client each time and list the tools left, then
  the user is disabled and `server_status` alone is left.
- The write tools create a folder and star, move and trash a message of
  the first test account, then put everything back. They also rename
  the folder and add and take off a keyword. A label is refused there.
- The draft tools write a reply draft there without the quote, with a
  file, replace it with the file of the stored draft and delete it.
- A user that may write drafts and share has its server attach a file
  by its bare name, found in the second of two temporary folders
  (`MAILBOX_MCP_ATTACH_DIRS`), and a PDF fetched from a link of the
  service (`MAILBOX_MCP_ATTACH_URLS`), each in a draft of the first test
  account, read back with its type and bytes and deleted. A path
  outside the folders writes no draft and is answered with both, and
  the link fetched a second time answers `404`. Nothing is sent.
- The send tools send three mails from the first test account to the
  second, one of them twice with the same call, one from a draft and
  one as HTML, and delete them for good.
- Grants with recipients and a send limit stop mails. One more mail
  passes the limit and goes to the second test account, deleted for
  good as well. The audit names each attempt.
- `whats_new` must name the changes of the write tools.

## `mcp_http.py`

`uv run python live/mailbox-mcp/mcp_http.py`

Checks the MCP server over streamable HTTP behind its bearer token,
read-only, with a service and database of its own.

## `mcp_passthrough.py`

`uv run python live/mailbox-mcp/mcp_passthrough.py`

Checks the MCP server's program `passthrough` with a service and
database of its own. The server keeps no token: the check connects
with a read user's API token as its bearer, lists the tools, calls
`list_accounts` and `server_status`, and is refused without a token
and with one the service does not know. Then a second user, who may
write drafts in the first test account, gets an address of its own on
a file server the check runs on `127.0.0.1`, set on the user's page by
the administrator with the password once more. The check attaches a text
file from that address to a draft of the first test account, reads it
back through the API and deletes the draft. A URL of the same file
server outside the address is refused before anything is fetched,
naming the user's address and no setting of the MCP server, and so is
a path. It sends nothing.

## `mcp_oauth.py`

`uv run python live/mailbox-mcp/mcp_oauth.py`

Checks the MCP server's program `oauth` against the
test authorization server and the test database, with a service of its
own as `connect.py` starts it, on `127.0.0.1:34480`, in a role made for
the run and dropped at the end. It starts the program `oauth` twice,
with public addresses `https` on names under `.example`, and the
service takes tokens for both. What DNS and a proxy with TLS
do in production, the way to the servers, is replaced: a request to
those names goes as plain HTTP to `127.0.0.1` with its Host header, a
request to any other host but `127.0.0.1` stops the check, and every
check of the SDK's client stays. The way with real TLS is not checked
here. It adds the first two test accounts and reads them, writes one draft and deletes it, and sends no
mail.
The first MCP server answers `401` with where to sign in, and its
document without a token. The MCP SDK's own client then goes the way
an app goes: the `401`, the document, the authorization server's own
document, its registration, the sign-in and the consent on the
service's pages, the token. With the token it lists the tools, calls
`list_accounts` and `server_status`, and, where the test accounts hold
a PDF, makes two links to it and uses one. The person sets an address
of their own on a file server the check runs on `127.0.0.1`, on their
user's page with the password and a code of their app, and the
session attaches a text file from it to a draft of the first test
account, which is read back and deleted. A URL outside the address and
a path are refused, nothing fetched. The second MCP server
refuses the token. A second app signs in at the second MCP server and
gets a token made for the second, which the second takes and the first
refuses. The authorization server renews the first token, the renewed
token goes on in the session the first opened, and `/v1/me` still
names the first address for it. Last the connection is ended in the
service: the link not used is gone, and the next request is refused. It prints the `401`s the
client read, the addresses it asked in order, without a query, the
names of the authorization request's parameters with the values of
`resource`, `scope` and `code_challenge_method`, what the consent
request asks for, and the addresses `/v1/me` names for the token. No token, code,
challenge, secret or mail content is printed. The app and its
connection stay at the authorization server until its `setup.sh` makes
it anew. When the first app does not get its token, the script
names the steps it leaves out for want of it.

## `mcp_production.py`

`uv run python live/mailbox-mcp/mcp_production.py [--published] [--keep]`

Sets up the production folder with connected apps,
`containers/production/mailbox-service-with-mcp-connector/`, for real,
as its README says, and removes it again. The Docker host is the shell
`LIVE_DOCKER_SHELL` of `live/.env` names, such as on Windows
`wsl -u root --` for the default WSL distribution, or this machine
without it. The check asks the project's ports on this machine, so
another host is none for it. Before anything else it tries how that shell
hands a script on, and ends when no way hands it on whole. The
folder's versioned files go there as a tar on stdin, into
`~/mailbox-production-check`, with an `.env` for the address
`https://production-check.example`, Caddy's own certificate authority
and the project `mailbox-production-check`. An override publishes
Caddy on `127.0.0.1:36443` and the service on `127.0.0.1:36080`, and
nothing else, and the check confirms it. After the setup it reads the
modes under `secrets/` and, where there, of `setup.log` on the Docker
host, the names alone: nothing but the folder `secrets/tls` and a
certificate authority gives the group or others a right. The two
images are built from the checkout and removed at the end, or with
`--published` are those of
the checkout's version. The check routes the address to Caddy's port
itself, with TLS and the name as the server name, so no request of it
leaves this machine. Nothing `setup.sh` prints is shown.

It adds the first two test accounts through the API of the project's
service and calls only `list_accounts` and `list_folders`: no mail is
opened, marked, sent, moved or deleted. Their passwords go into that
service alone and end with its volumes. Then, through Caddy: the MCP
server's `401` and its document, Hydra's document, and no admin API.
`admin` signs in with the one-time password of `setup.sh`, chooses a
password, makes a token and adds an authenticator app. The MCP SDK's
own client signs in as an app and lists the tools. Hydra, the service
and the MCP instance are restarted: the same token works on, and Hydra
renews it. After Hydra's janitor the connection works on. Hydra's
database is dumped and restored as the folder's README says: the token
works on and renews. Last the connection is ended through the API, and
the next request is refused. No token, code, challenge, secret or mail
content is printed.

At the end the project goes with its volumes and networks, its folder
with the secrets and the images built, also after a failure. `--keep`
leaves it, `--down` removes it later. `--public HOST` sets the folder up
for that address and stops after the setup, for a person to add the
connector from an assistant through a proxy in front of Caddy's port.
The ports stay on `127.0.0.1`. `setup.log` of that folder keeps all
`setup.sh` printed, the recovery key and the one-time password of
`admin` among it, readable by the shell's user alone. `--down` removes
it with the folder.

## `ui.py`

`uv run python live/mailbox-service/ui.py`

Checks the configuration UI against the test accounts.

- It connects the second test account through the UI, reads the inbox
  by conversations, and writes a folder, a draft and a reply draft on
  the first and removes them. It sends one mail from the first to the
  second, which it stars, marks read and gives a keyword there, then
  deletes for good on both sides. At the end every mail and draft of
  this check in the sent folder and the drafts of the first account and
  in the inbox of the second, of this run or an earlier one, is deleted
  for good, found by its subject, and at the start a folder of its name
  an earlier run left.
- It also makes a user, a role and a token and uses the token on the
  API, reads the state of the service on the overview and the Accounts
  list, adds and removes a webhook, shows the recovery key of its own
  service, reads its log and its settings, adds a host of connected
  apps on the settings page with the password once more and removes
  it, makes a user with a one-time password and reads the audit of
  administration.
- A user of its own adds two devices of the second factor's first
  method, TOTP, from the keys of their QR codes, renames one, signs in
  with a code of each and a recovery code, and has them removed by
  itself, the admin and the host.

## `microsoft.py` and `gmail.py`: what they keep

Both run a service of their own at `http://localhost:8080`, which the
redirect address of the sign-in needs, so no other service may use that
port. Its database stays between runs, in `data/live-microsoft/`,
`data/live-microsoft-project/` with `--project`, and `data/live-gmail/`.
It holds the encrypted refresh token, and beside it the master key and
the password and a token of its user `admin`. The OAuth app of `live/.env`
is taken over into the database before each start, so a renewed one
counts at the next run. `--connect` signs the account in again that the
database holds already, and a run takes a connected one.

## `microsoft.py`

`uv run python live/mailbox-service/microsoft.py --connect` once (a person signs in in
the browser), then `uv run python live/mailbox-service/microsoft.py` checks the adapter
against the Microsoft test account in `live/.env` with an app of your
own, named there as well. With `--project` both use the project's app:
`--connect` prints a code a person enters at Microsoft, and with
`--show` the address of the account to sign in with. How an app is
set up: [MICROSOFT.md](mailbox-service/MICROSOFT.md).

- It makes and removes a folder and a reply draft there, sends one mail
  with a file from it to the first test account and deletes it for good
  on both sides. An empty folder of the check's name that an earlier run
  left is removed first.
- The send names the sent copy, whose text and file are as sent, and
  the mail arrives under the Message-ID the send answered.
- A reply to the copy goes to the first test account too and names what
  it answers. The copy then carries `$answered`, which the check takes
  off, and it puts `$forwarded` on.
- It gives the sent copy a keyword and takes it off, reads its
  conversation, and checks that the change feed learns of the sent copy
  through Graph delta queries.
- With `--large` it reads, then sends one mail of about 7 MB alone, its
  files one by one, a large one through an upload session, which must
  arrive whole.
- With `--marks` it reads, then puts `$answered` and `$forwarded` on the
  newest mail of the inbox and takes them off, and sends nothing.
- With `--outbox-draft` it stores a draft, reads it twice and deletes it
  again, and sends nothing: the outbox sends a queued draft only while
  it reads the same.
- Where a mail of the inbox has inline images, they must be listed and
  download.
- A report of non-delivery of an earlier run in the inbox of the
  Microsoft test account is deleted for good, and so is every mail of
  this check left in either account.

## `gmail.py`

`uv run python live/mailbox-service/gmail.py --connect` once (a person signs in in the
browser), then `uv run python live/mailbox-service/gmail.py` checks the adapter against
the Gmail test account in `live/.env` with the Google client of your
own. How the client is set up: [GOOGLE.md](mailbox-service/GOOGLE.md).

- It makes a label inside a label, renames the outer one and removes
  both, writes, replaces and deletes a draft, sends one mail from the
  Gmail test account to the first test account, deleted for good there,
  stars, labels, unlabels and labels again, reads the thread of and
  archives the copy in Sent, deletes it for good, and checks that the
  change feed learns of it through Gmail's history. Empty labels of the
  check's name that an earlier run left are removed first.
- It gives the copy in Sent the keyword `mailbox-live`, which the
  service keeps as the label `Keywords/mailbox-live`, checks that it is
  no folder, that a move keeps it and that the change feed names the
  mail, and takes it off again. The labels `Keywords` and
  `Keywords/mailbox-live` stay in the account for the next run: the
  folder routes of the service do not reach them.
- Then the first test account sends one mail to it, which must arrive
  in the inbox, be found, open and turn read. A move to the role
  `archive` puts it into All Mail alone, and a move puts it back into
  the inbox.
- A reply draft to it and a reply sent back must be in its thread.
- All is deleted for good on both sides.

## `pop3.py`

`uv run python live/mailbox-service/pop3.py`

Checks the POP3 adapter against the test mail server in a container:
one mail from the first account to the second, read, found by the sync
and deleted for good. The server is made by
`sh containers/test-mail-server/setup.sh`
([its README](../containers/test-mail-server/README.md)).

## `jmap.py`

`uv run python live/mailbox-service/jmap.py`

Checks the JMAP adapter against the same server, with a service of its
own as a process: one mail from the first account to the second,
reported by push, found in the folder `all`, its thread read, changed,
put in a folder and back, a draft, left out of `all` in the trash, then
deleted for good on both sides.

## `imap.py`

`uv run python live/mailbox-service/imap.py`

Checks the IMAP adapter, with SMTP for sending, against the same server,
with a service of its own as a process: one mail from the first account
to the second and to an address the server does not know, which the send
names as refused, reported through IDLE, found in the folder `all`, its
thread read, changed, moved into a new folder that is renamed with the
mail in it, moved back, a draft replaced under its id, the summaries of
the mail and the draft read by id in one request equal to their rows in
the lists, an unknown id left out, the mail left out of `all` in the
trash, then deleted for good on both sides. The folder is deleted as
well.

## `outbox.py`

`uv run python live/mailbox-service/outbox.py [--bots]`

Checks the outbox against the same server, with a service of its own as
a process and its runner beside it. The first account sends to the
second over IMAP, its SMTP through a TCP relay of the script that
passes the bytes on as they are and can turn connections away, so no
container is stopped. A mail put into the outbox goes out once in the
background, arrives, has its copy in the sent folder and its draft
gone, and the audit of sends holds `queued` and `sent`. A mail for two
minutes ahead waits, then goes out. One for an hour ahead is cancelled,
its draft stays and is deleted. A draft queued for a minute ahead and
changed in the meantime is not sent. With the relay turning connections
away, a queued mail waits with `provider_unavailable`, and once they go
through again it goes out exactly once. `--bots` runs the first three
steps between the first two test accounts of `live/.env` as well. Every
mail of the check is deleted for good at the end. It takes about five
minutes, with `--bots` about eight.

## `postgres.py`

`uv run python live/mailbox-service/postgres.py`

Checks PostgreSQL as the storage of the service against the test
database (`containers/test-database/`) and the test mail server, with a
service of its own as a process and its log in a file. Two roles with a
schema each are made on the test database and dropped at the end. On
SQLite the first account of the test mail server sends to the second,
and the change feed names the mail. The service stops, `storage move
--to postgres --check` and `storage move --to postgres` move its
records into the first schema, and the service starts on PostgreSQL
with the same token: a second mail arrives, and the feed goes on from
where it was. `backup` writes format 3, and `restore` reads it into the
empty second schema. Then the test database is stopped with `docker
stop`: `/health` answers 503 with `service_unavailable`, the service
keeps running and its log says once that the database is away. Started
again, `/health` answers 200, the log says once that it is back, and a third
mail arrives without a restart. Every mail is deleted for good at the
end. The command of Docker comes from `LIVE_DOCKER` in `live/.env`,
else `docker`.

## `connect.py`

`uv run python live/mailbox-service/connect.py`

Checks connected apps against the test authorization server
(`containers/test-authorization-server/`) and the test database, with
a service of its own as a process on `127.0.0.1:34480`, where the
authorization server sends browsers, on PostgreSQL in a role made for
the run and dropped at the end. No mail account at all: it sends no
mail and reaches no mailbox. The administrator adds an authenticator
app on the page Second factor and signs in again with a code. An app
registers at the authorization server and starts a sign-in with PKCE,
the service signs the person in and asks, the person allows, and the
app takes its token. The token reads `/v1/me`, which names the one
address set, since the app asked for none. Its refresh token is
refused as a bearer. The authorization server
renews the token, and `/v1/me` names the address for the renewed one
too. The previous refresh token renews once more inside the grace time
the authorization server keeps it for. The connection is listed by REST
and ended, the renewed token is refused at once, since an end through
the service drops what it kept (one at the authorization server alone
shows within 30 seconds), and neither the newest nor the previous
refresh token renews. A second
app is allowed and stays. An app that goes back to a host not allowed
is refused on a page of the service, and a user without a second factor
reads what is missing. The service's removal of the apps nobody
connected with then runs once against the authorization server, with
an age of zero, counted from a second ahead because the authorization
server rounds the time of a registration to the second, up as well: an
app registered and left alone is gone, and so is
every other app of the authorization server that no connection of the
run's user names, also those of earlier runs. The second app stays.
Last, what the admin API answers where the service relies on it: the fields of a consent request, a sign-in and a
consent used before, an unknown challenge, the connections in pages of
one, and ending all of a user's connections. No token, code, challenge
or secret is printed. The connections it made, and the second app, stay
at the authorization server until its `setup.sh` makes it anew.

## The agents

The live checks of the agents run against a setup of their own,
[containers/live/mailbox-agents/](../containers/live/mailbox-agents/README.md):
a mail server with two accounts made for it, the agents' own, filled with
invented mail, and `books@agents.test`, where a forward of the agents
goes, a mailbox service and a model gateway. None of them reaches a test
account of `live/.env`. Each reads
`containers/live/mailbox-agents/secrets/agent.env`, or the file
`--env-file` names, and stops with exit code 2 when the mailbox service
of its settings is not the one of that setup, at port 38081 of this
machine. How they fit into the tests of the agents:
[testing.md](mailbox-agents/concept/testing.md).

| Check | Against | Writes |
|---|---|---|
| `live/mailbox-agents/agents_smoke.py` | the agents' test account | nothing |
| `live/mailbox-agents/categorization.py` | the agents' test account | the keywords of `categorization`, the keyword of the second dimension of its list among them, taken off again. It checks that no message leaves its folder and no folder is made. One model call per message no sender rule settles, in each of its two runs |
| `live/mailbox-agents/chain.py` | the agents' test account | two instances of `categorization` and the actor `filing` with the lists of `containers/live/mailbox-agents/chain/`, and `summarizing` in `suggest` behind `bookkeeping`: keywords per partner and `agent-invoice`, the signs of the instances, moves by `filing` into `Providers/<partner>` and `Providers/<partner>/Invoices`, `agent-summarized`, a partner keyword set and changed by hand, all put back. The folders made stay. One model call per message of the inbox, and one per message of 600 characters or more for `summarizing`, none for a correction |
| `live/mailbox-agents/filing.py` | the agents' test account | the actor `filing` with `config/benethos-mailbox-agents/filing.example.json`: a partner keyword and `agent-invoice` on the invoices of CloudHost and Telco, set as a person would, both moves recorded in `shadow`, made in `full` into `Providers/<partner>/Invoices` with `agent-filed`, one moved back by hand, all put back. The folders made stay. No model call |
| `live/mailbox-agents/forwarding.py` | the agents' test account, the service's administration | the actor `forwarding`: as the administrator of the live setup, signed in through the UI, a token of one day and a user with `mail.read` and `drafts`. `agent-invoice` on two invoices, set by the user `agents`. Drafts of forwards to `books@example.org`, inline and as an attachment, in the drafts folder, then deleted. The keyword taken off, the user deleted, the token revoked. Nothing is sent. No model call |
| `live/mailbox-agents/forwarding_send.py` | the agents' test account, `books@agents.test`, the service's administration | the actor `forwarding` with a rule that sends: as the administrator of the live setup, a token of one day and four users of its own, one with a grant to send narrowed to `books@agents.test` and five a day. `agent-invoice` on two invoices. One forward SENT, inside the Stalwart of the setup alone, to `books@agents.test`, through the outbox. Then the mail of books, the copy in sent mail, the drafts, the keywords, the users and the token deleted. The outbox keeps its jobs. No model call |
| `live/mailbox-agents/summarizing.py` | the agents' test account | the agent `summarizing` over the inbox, every run in a state file of a temporary folder and every mail given to the model: the form `card` in `shadow`, which changes nothing, and in `suggest`, which sets `agent-summarized` on every mail it decided, taken off again. The command `cockpit` as a process on the state of that run, with a secret of that folder, shows the fields on the instance's page. The forms `quotes` and `text` and the unit `thread` in `shadow`. It checks that no message leaves its folder. One model call per message of the inbox in each of its five runs |
| `live/mailbox-agents/handover.py --host ADDRESS` | the agents' test account, the service's administration, the gateway | `bookkeeping` and `summarizing` in `suggest` behind it over the inbox, then the actor `handover` in `full` under a user of its own, with a rule that includes the text and the attachments and names the result of `summarizing` alone: one invoice handed to a small agent of the check behind LiteLLM, which fetches its link, with the summary and without the categories of `bookkeeping`. `agent-invoice`, `agent-summarized` and `agent-handed-over` set and taken off again. As the administrator of the live setup a token of one day and two users of its own, one with `mail.share`, in the gateway two agents, all deleted at the end. It reads the gateway's container log for a word of the invented mail and prints only a count. One model call per message of the inbox for `bookkeeping`, one per invoice for `summarizing` |
| `live/mailbox-agents/verified.py` | the agents' test account, `books@agents.test`, the service's administration | two forged mails of CloudHost SENT inside the Stalwart of the setup, by `books@agents.test` with a fresh password, to the test account, then `categorization` in `full` with a list of one group, with `"sender_check": "required"` and without it: `agent-partner-cloudhost` set and taken off again. As the administrator of the live setup a token of one day, which deletes the two forged mails and is revoked at the end. No model call |
| `live/mailbox-agents/alike.py` | the agents' test account, `books@agents.test`, the service's administration, the gateway | four notices of an invented energy supplier and one personal letter SENT inside the Stalwart of the setup, by `books@agents.test` with a fresh password, to the test account, then `categorization` in `shadow` with a list of one dimension that names `alike`, in a state file of a temporary folder: with the control share at 100 every mail asks the model, with 0 a new notice takes the category of the earlier ones, and after `examples` are embedded anew under `mail-embedder-cpu` a further notice does too. As the administrator of the live setup a token of one day, which deletes the invented mails and is revoked at the end. No keyword is set. Four model calls through `mail-classifier`, one embedding per mail and one per example embedded anew |
| `live/mailbox-agents/peers.py --host ADDRESS` | the agents' test account, the gateway | the entrance for peers over A2A of `categorization` with the list `bookkeeping` and `A2A_FIELDS` set, asked directly and through LiteLLM. It reads two messages and changes nothing of the mail. In the gateway it enters two agents and deletes them. Two model calls asked directly, two through the gateway |
| `live/mailbox-agents/cockpit.py` | the agents' test account | nothing there. `backfill` of `counting` into a state file of a temporary folder, with its profile, then the command `cockpit` as a process with a secret of that folder: signed in, the overview, the table of the instances at `/agents` and the pages read with and without the token of the service, every row of the instance's page with its subject and sender, the page timed after the backfill and after a pause, a wrong secret refused. No model call |
| `live/mailbox-agents/postgres_state.py` | the agents' test account, the test database of `containers/test-database/` | nothing on the account. On the test database, with `storage provision --apply`, the roles and databases of three instances of `counting`, a database a mailbox service opens and closes, and the roles `agents_read` and `agents_cockpit` where they are missing. `backfill` of two instances into their databases, the read taken back by one, a state file moved into the third, and the container of the test database stopped for 15 seconds with `docker stop` while a worker runs, then started again. Every database and role it made is dropped at the end. The command of Docker is `LIVE_DOCKER`. No model call |
| `live/mailbox-agents/gold.py` | the agents' test account | nothing there. It writes `gold-<agent>.jsonl` beside the settings file it reads, `containers/live/mailbox-agents/secrets/` by default, or into the folder `--out` names |

`live/mailbox-agents/clone.py` is no check: it copies a mailbox into an
account of its own in that setup, or in the Stalwart and service a
target file names, so the agents can run on real mail in every stage
([a copy of a real mailbox](../containers/live/mailbox-agents/README.md#a-copy-of-a-real-mailbox)).
The account it copies counts as no test account: it is only read.

| Where | Reads | Writes |
|---|---|---|
| the account of a mailbox service named in `containers/live/mailbox-agents/secrets/clone/<name>/source.env` | through the REST API, with a token whose user may only read that account: its rights, its folders, the messages of the chosen folders of the last `--days` days, 30 by default, or of all days, and each of them as it came | nothing. The script stops for a token that may do more than read |
| or the mailbox over IMAP named in that file | with its password over implicit TLS: its folders and their counts with `LIST` and `STATUS`, each chosen folder opened with `EXAMINE`, its messages of those days with `SEARCH`, and each of them with `FETCH` of `BODY.PEEK[]` | nothing, not even a message's `\Seen` |
| the setup's Stalwart, as its administrator | the account `<name>@agents.test` | the account with a random password, and the copy in folders of the same names |
| the setup's mailbox service, through a token of one day of its administrator, revoked again | the account `<name>@agents.test` | that account, a user `<name>` with `mail.read`, `mail.write` and `drafts`, and its token in `secrets/clone/<name>/clone.env` |

`--list-folders` reads the folders of the source alone and writes their
list into the copy's folder. `--remove` deletes the user, both accounts
and `secrets/clone/<name>/`, in Stalwart only the account the script
made. The copy is real mail: the script prints
counts alone.

## The security test

The security test of the service runs against a setup of its own,
[containers/pentest/mailbox-service/](../containers/pentest/mailbox-service/README.md):
six instances, each with a Stalwart of its own holding the accounts
`scan1` and `scan2` on `pentest.test`, filled with the invented mail of
the agents' live setup. It reaches no test account of `live/.env` and
nothing outside its networks, the host included, and the host reaches
it only through `docker exec`: its network has no address on the host.

| Script | Against | Writes |
|---|---|---|
| `setup.sh` | the Internet, for the images, the nuclei templates and the pull of the service's base image, before any instance starts | per instance: the two accounts, their mail, two users, `small` and `other`, four tokens (one revoked), a draft, a webhook, a send waiting in the outbox, a link to an attachment and a role, in volumes of its own, on the instance `connect` also an authorization server and two invented apps connected as `other`, and Stalwart's rule that refuses recipients outside `pentest.test`. Its secrets go to `secrets/<instance>/` |
| `run.sh` | the instances alone | whatever the scanners manage to change: as the administrator they create, change and delete users, roles, tokens, accounts, folders, mail, drafts and webhooks. Mail it sends goes no farther than the instance's Stalwart, and the webhook's name resolves nowhere. Afterwards the instances are spent. The reports go to `reports/` |
| `sast.sh` | the Internet, for Semgrep's rules and, after `down.sh`, for the build of the service's image, then a `git archive` of `HEAD` in a temporary folder | the reports, in `reports/`, and the service's image when it was missing |
| `down.sh` | Docker on this machine | removes the instances, their volumes and networks, the service's image built for them and the images a setup pulled |
