# Ideas

Collected, not decided. An idea moves into [CONCEPT.md](mailbox-service/CONCEPT.md) once it
is designed, and into [ROADMAP.md](ROADMAP.md) once it is scheduled. Until
then nothing in the code depends on it.

## Sender identities, aliases and signatures

Many people send from more than one address in the same mailbox: `info@`,
`rechnung@`, a personal alias. Sending needs an "as whom", and each
identity may have its own signature and reply-to.

- JMAP models this as `Identity`, Gmail as "send-as" addresses, Graph as
  shared or delegated mailboxes. IMAP has nothing: identities would be ours,
  stored per account.
- API sketch: `GET {acc}/identities`, and `identity_id` on send and drafts.
- Rights: may a user send as every identity of an account, or only as some?
  That could be a grant constraint like `recipients`.

## A project app for Google, as for Microsoft

With Microsoft every installation signs in through the project's app.
For Gmail each one needs a Google client of its own, or an app
password (docs/mailbox-service/GOOGLE.md). A project app would spare that. It needs:

- **Google's verification and a yearly security assessment (CASA)**,
  since every Gmail scope that reads mail is restricted. Google charges
  nothing, the approved labs do: quotes range from about 500 to a few
  thousand dollars a year, and the review takes weeks. Further a privacy
  policy, a verified domain and a demo video. Without verification a
  client is limited to 100 users over its whole life, across every
  installation.
- **A way back for the browser.** Google offers no sign-in with a code
  for Gmail. A project app reaches `localhost` only. A server needs a
  redirect service run by the project, which passes the sign-in on to
  the installation named in the state, as Home Assistant does with
  my.home-assistant.io. PKCE keeps the code useless to that service.
- **A single point of failure.** If Google suspends the app, every
  installation loses Gmail at once.
- **An open question:** whether an installation on the operator's own
  server counts as "a server" under Google's assessment rule. To be
  asked of Google before anything is built.

Worth it once the project has users beyond the 100 a client of one's
own allows, and a budget for the assessment.

## Gmail pushes through Cloud Pub/Sub

Gmail tells of changes only through Cloud Pub/Sub: `users.watch` names a
topic, Gmail publishes to it, and the watch runs out after 7 days unless
renewed. Today the worker asks Gmail's history every
`MAILBOX_SERVICE_SYNC_INTERVAL` seconds instead (CONCEPT 5.5).

- Needs more of Google Cloud: a topic, a subscription, and the right of
  Gmail's service account to publish to it.
- A pull subscription works without a public address: the worker asks
  the subscription and wakes the account's sync. A push subscription
  needs an HTTPS endpoint the service would have to offer.
- Gives `PUSH` and with it `wait_for_change`.

## One thread for every IDLE connection

Today each watched account holds a thread while it waits in IDLE, at
most `MAILBOX_SERVICE_SYNC_WATCHERS` of them. One thread could hold all
IDLE sockets in a `selectors` object and wake the account's sync task
when its socket becomes readable. Worth it once accounts go into the
hundreds, or when the IMAP session is rebuilt anyway.

- The one thread must never wait on a server: login, `SELECT`, the
  renewal every 25 minutes and the logout stay in the pool, short and
  per account, with socket timeouts. The thread only waits.
- TLS buffers data the file handle does not show: check `pending()`
  as imapclient's `idle_check` does, or changes go unseen until the
  next record.
- `wait_for_change` keeps its signature: the adapter registers with
  the watcher and waits for an event. The worker does not change.
- Tests need a real handle: socket pairs, or an injectable wait.
- `selectors` on Windows falls back to `select`, 512 handles.

## Safe display of HTML mail

- Never load remote content. A tracking pixel tells the sender that a mail
  was opened, and when, and from where.
- For the model this is built: HTML converted to text, hidden content
  dropped (CONCEPT 7.7).
- Left for the configuration UI or other clients: sanitized HTML, remote images
  replaced by placeholders, links shown with their real target.

## Attachments for the model

- Text extraction from PDF and Office documents, so the model can read
  an invoice without a download. Today `get_attachment` hands the pages
  of a PDF over as images, text types as text and images as images
  (CONCEPT 8), with limits on size, pages and characters.
- **Attachments in the summaries.** A listed message says only
  `has_attachments`. Naming its attachments, with name, type, size, id
  and whether inline, would show in search results what is attached
  without opening the mail, in the MCP server and in the UI. IMAP reads
  BODYSTRUCTURE while listing anyway, JMAP has the property on
  `Email/get`, Graph needs `$expand`, Gmail the full form of every
  message, and POP3 cannot, so a capability would say that the list
  carries nothing there (UNIFORM.md, rule R5). It changes the summary's
  contract and belongs in a version of its own.
- **Attachments as MCP resources.** A person picks an attachment in the
  client and attaches it to the message, with no download and no tool
  call. It needs the item above: the server lists the newest N messages
  with attachments across the token's accounts, fresh on every
  `resources/list`, without a copy of its own, bounded in messages and
  entries, and only with `get_attachment` in the grant. Reading goes
  through the REST API with the token's rights and a size limit of its
  own, since a resource reaches the model whole, where the tool renders
  pages. The name carries account and subject before the sender's
  filename, since no marker separates sender content from the person's.
  Measured on 2026-10-16: Claude Desktop lists resources once at start,
  does not re-list on `resources/list_changed`, and starts a stdio
  server twice, one process for the lists and one for the calls. In
  such a client the list is the state of the start, and a list filled
  from the session's tool calls would never be seen. Notifications are
  not worth building until a client re-lists.
- **An attachment on disk.** `save_attachment` writes an attachment
  unchanged into a directory of the configuration, for a person who
  needs the file, or a program on the same machine that takes paths
  only. The link of `share_attachment` covers service to service over
  the network.

## The standard library's mail parser instead of imap-tools

Since the switch to IMAPClient (CONCEPT 5.1), imap-tools is left only for
its mail parser in `data/mail/parse.py`. The standard library's `email` module
could take that over and drop the dependency. It would have to handle the
encoding traps of CONCEPT 5.10 as well, which the fixtures check.

## A policy file for the MCP server

A file beside the MCP server that names the tools it offers, nothing
enabled by default. It would matter only where a user may do more than
its MCP server should offer, e.g. may send but the model should only
draft. An option of the MCP server, such as leaving out the send tools,
would do the same with less.

## More for the UI sign-in

TOTP came on 2026-10-09 as a choice per user, passkeys as its second
method on 2026-11-18 ([AUTHENTICATION.md](mailbox-service/AUTHENTICATION.md)). Left for
later:

- A switch for the operator that requires a second factor, for everyone
  or for users with `users.manage` (AUTHENTICATION.md 9).
- A passkey in place of the password, a sign-in without one.

## Beyond the static API token

Collected 2026-10-09. Today the REST API takes a static bearer token
(CONCEPT 7.5): random, stored as a hash, revocable, with an optional
expiry of at most ten years. Whoever copies it from a settings file, a log or a proxy can use
it until it is revoked or expires. Three steps, each building on the one
before:

1. **A life cycle for the token.** A maximum lifetime as a setting.
   `POST /v1/tokens/{id}/rotate` makes a new token and keeps the old one
   valid for a short overlap, so a client changes without an outage. A
   response header warns of a near expiry, and `mailbox-client` and the
   MCP server log it. A checksum in the token lets a leak scanner tell a
   real token from noise. Nothing changes for a client, curl included.
2. **Short-lived tokens from the service itself**, OAuth 2.0 with
   `POST /v1/oauth/token`. A new credential kind of a user, an API
   client: it holds a public key, and the client proves itself with
   `private_key_jwt` (RFC 7523), so the service stores nothing a thief
   could use. The grants `client_credentials` and `refresh_token`. An
   access token lives about ten minutes. It stays opaque and hashed as
   today rather than a JWT, so a revocation takes effect at once. A
   refresh token changes with each use, and an old one used again
   revokes the whole chain. `mailbox-client` fetches and renews the
   tokens, and the MCP server gets this through it. The static token
   stays for scripts.
3. **Tokens bound to a key**, DPoP (RFC 9449). Each request carries a
   small signed proof, so a stolen access token is of no use without the
   private key. Most clients cannot do this, but `mailbox-client` is
   ours, so every client of the project would.

mTLS would bind a token to a certificate as well, but it depends on the
proxy and on keeping certificates. On the side of the client, a token in
the keyring of the operating system rather than in a `.env` file lowers
the risk of a leak without any change to the protocol.

## The master key from systemd

Left open on 2026-10-06, with the key file (CONCEPT 7.3). A service run
by systemd could read its key from `$CREDENTIALS_DIRECTORY`, which
`LoadCredential=` fills. systemd keeps the file apart and readable by the
service alone, and the operator names no path of its own.

## A framework for the assembly

Collected 2026-10-07, when `main.py` became `assembly/`. The services are
wired by hand in `assembly/domain.py`, and that is enough while each
lives as long as the service. A container of services such as `svcs`
would pay off once one of these comes: services that live for one
request, plugins found through entry points, or wiring chosen by the
settings rather than in code.

## Parts of words in every search

CONCEPT.md open question 5 asks the same. The search runs on the
provider's server, so how text matches differs
per provider: IMAP finds parts of words, Microsoft beginnings of words,
Gmail whole words only (docs/mailbox-service/UNIFORM.md, decision 6.7). A search for
`rechnung` finds "Stromrechnung" on IMAP alone, and "Rechnungsnummer"
on IMAP and Microsoft. Finding parts of words on every account needs
the service to search itself.

- **An index of the headers.** The message index also keeps subject,
  sender and recipients. `from`, `to` and `subject` then find parts of
  words on every account, while `q` stays the provider's. For the
  first time the service would keep content of the mail, if only
  headers: the backup, the deletion of an account and the sync carry
  it along.
- **An index of the whole text.** The same for the body. Far more
  storage and time to sync, and the mail's content at rest in the
  service.

## Breaking changes found against the last release

Collected 2026-11-18. `docs/mailbox-client/client-interface.json` and
`docs/mailbox-common/common-interface.json` show every change of the two libraries as
a diff. A tool such as `griffe check` could compare the packages with
the last release tag and name the changes that break a caller, a
removed name, a parameter gone or moved, a default changed, as a check
of the CI or of a release. It needs a development dependency and the
history of the repository in the CI, and it names breaks only, not
additions.

## Moving mail as a right of its own

`update_message` covers keywords, read and unread, the star and the
move between folders. A user that should only mark mail gets the move
with it, and a move into a remote folder can make a mail as good as
gone for its owner. Since 0.8.0 a move into the trash or a folder below
it needs `delete_message` as well. No change moves a message into the
drafts folder: that answers `400`. Every other move still comes with
`update_message`.

- A right of its own for the move on the same route, as
  `delete_message_permanent` is one for `DELETE` with `permanent`.
- Who would use it: a tool that only labels, an assistant over MCP
  that may mark and not tidy.
- Open: with Gmail a label a person made is a folder as well, so
  labelling and moving are not apart there. A keyword is apart since
  2026-11-29, a label below `Keywords`. And a new right changes every
  grant that names single operations.
- Asked for once so far.

## A list and a move of ours at the same time

A list across several accounts reads every account first and gives
the messages our ids afterwards. A move made through the service that
ends in between leaves the list with the old place of the message.
The index no longer knows that place, so it gets a new id. That id
answers `404`. The feed reports it as `message.created` and, with the
next sync pass, as `message.deleted`. The message keeps its own id
all along.

- Seen on 2026-11-19 in a test that forces the timing, on one IMAP
  account. Not seen at a mail server: 60 moves beside 63 lists showed
  none.
- A list of one folder of one IMAP account leaves no room for it
  between the read and the ids.
- A fix would let a list notice a change of ours as a sync pass does,
  and read again.

## Settings changed while the service runs

Every setting is read once at the start, from the environment or the
settings file. A change needs the operator at the machine and a restart.
Many of them are an administrator's matter: a limit, how long a session
lives, the hosts the sign-in of a connected app may go back to.

- **One source at a time.** Until an import the environment and the
  settings file apply as today. `settings import` copies what they name
  into the database and makes the database the source. It writes no
  file. From then on a setting is read from the database, and from
  outside only when someone asks for it.
- **What stays at the start:** what the process needs before it reads
  its database and what binds it to its machine. The address and the
  port, the storage and the master key, where the authorization server
  is, the hosts that may resolve to private addresses.
- **What could change while it runs:** the limits and the lifetimes
  (requests a minute, sessions, links, the lockout of the sign-in), how
  long records are kept, and the settings of connected apps (the hosts a
  sign-in may go back to, the MCP servers whose tokens are taken, the
  second factor). Later what a running part reads: the interval of the
  sync worker, the retries of webhooks, the pace towards an IMAP server.
- **How:** a table of settings. `GET` and `PATCH /v1/settings`, naming
  for each value where it came from: the default, outside, or a change.
  A right of its own, and every change in the audit of administration.
  A page under the system pages with, for each setting, a way back to
  the default and a way to take the value named outside. `settings
  list`, `set`, `unset` and `import` on the command line, and a command
  that makes the settings file the source again.
- **A new installation** would have the database as the source from its
  first start and take the values named outside once.
- **In steps:** first a page that only shows what applies and where it
  comes from, built (CONCEPT 7.10). Then the store with one group of
  settings, connected apps, built with its commands on the host and the
  page that changes them (CONCEPT 7.10). Then the others.
- **Open questions:** whether a client id and its secret for Microsoft
  or Google belong on a page, encrypted under the master key and never
  shown again, or stay in files. What the MCP server takes from the
  service this way: which caller may attach a file from where is a
  question of its own. The agents and their lists.

## Changing a setting through the API

The settings are read through the API, and changed on the page and on
the command line of the host. A change through the API would serve
whoever administers the service from another machine or from a
script.

- **The open question:** on the page a change of a confirmed setting
  asks for the password once more and the second factor. A call with a
  token has no such step. Such changes could stay on the page alone,
  need a right of their own, or ask for another kind of confirmation.
  None of them is chosen.
- **What it would bring:** a setting set, set back to its default and
  taken from the configuration, in both clients. No tool of the MCP
  server.

## Calls to the storage side by side

Measured on 2026-12-20 with the service in one process, on SQLite and on
PostgreSQL 19 on the same machine. Calls with an API token ran one after
another on both, however many came at the same moment. The storage is
called in the thread of the event loop, so the time one call spends in
the storage is a wait for every other call. The time a call waits for a
mail server overlaps with other calls.

- **Changed right after:** the note of a token's last use on every
  call, and four reads for the caller where one does.
- **Storage calls in threads, several connections:** the storage hands
  out one connection behind one lock. On PostgreSQL several connections
  would let calls run side by side, once the calls leave the thread of
  the event loop. That touches every call of the web layer into the
  storage, and the rule that a token is checked on the event loop, so
  a wrong token and its count never meet. A concept of its own.
- **A file keeps one writer:** SQLite could read side by side and
  would still write one at a time. In the measurement a read took
  several times longer on the server than in the file.
- **Not measured yet:** a page of the UI with its session, a call of a
  connected app with its question to the authorization server, the
  agents, and a database on another machine.
- **A measurement to repeat:** the run was a script outside the
  repository. A check under `live/` would let a change be compared
  with the state before.

## PostgreSQL as the only storage

The service and the agents keep their records in SQLite by default and
in PostgreSQL as an option. Every schema revision and every test of the
storage holds on both.

- **What one storage would give:** one dialect for every revision and
  no difference between the two to guard, such as how a counting key
  goes on after a move.
- **What SQLite gives today:** a start without a container and without
  a database server, a state file for each instance of an agent, and a
  suite that runs without a server.
- **Speed is no reason for it:** in the measurement of 2026-12-20 (see
  "Calls to the storage side by side") both served calls one after
  another, and a read took longer on the server than in the file.
- **In steps:** several connections on PostgreSQL where a measurement
  shows a gain, with SQLite for one person on one machine and for the
  tests. PostgreSQL alone would come with 1.0 at the earliest, since it
  moves every installation that runs on a file. `storage move` does that
  today.
- **Open questions:** what starts without a container then. What the
  suite runs on. Whether the agents follow the service or keep their
  file.

## Further

- **A marker on mail sent through the API**, for example a header naming
  the user, so it can be traced later which mail a script or an assistant
  sent.
- **Live Public Suffix List** in addition to the bundled one (CONCEPT 5.8),
  for example a file the operator keeps current.
