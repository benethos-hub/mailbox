# Roadmap: the service, `mailbox-service`

Part of the [roadmap](../ROADMAP.md). What each item means is designed
in [its concept](../mailbox-service/CONCEPT.md), whose section numbers
the items name.

## Done

- Configuration UI under `/ui` (1.1), brought forward on 2026-09-24:
  - **frame: server-side session, CSRF, security headers, layout**, done
  - **accounts: connect through autodiscovery or by hand, change, verify,
    remove**, done
  - **users, roles and their grants, tokens**, done
  - **reading mail: every inbox, folders, search, a message, attachments**,
    done
  - **writing: flags, moving, deleting, folders, compose, reply, forward,
    drafts, sending**, done
  - **the audit of sends**, done
  - **the service log: every line on stderr with time, level and source,
    each secret masked, the newest 1000 on a page for the admin (UI
    6.5, CONCEPT 7.4)**, done, live-checked in `live/mailbox-service/ui.py`
  - **the service log activity by activity ([LOGGING.md](../mailbox-service/LOGGING.md))**,
    done: every line an activity of `domain/activity/catalogue/`, one
    module per area, the MCP server's lines described in LOGGING.md as
    well, and the HTTP
    request limit with every limit a setting ([LIMITS.md](../mailbox-service/LIMITS.md))
  - **the audit of administration of [AUDIT.md](../mailbox-service/AUDIT.md)**, decided
    2026-10-05 (PERMISSIONS.md 8.6), done: the table `activity`,
    `GET /v1/audit` with `audit` in `service`, the Audit page and the
    Recent activity card
- **`gmail` adapter with OAuth, own Google Cloud client per deployment
  (5.5)**, built: the client in the settings, the sign-in in the
  browser only, labels as folders with "All Mail", flags, moves,
  trash and delete for good, drafts, sending, the search filter as a
  Gmail query (`docs/mailbox-service/GOOGLE.md`). Checked live against a Gmail account
  (`live/mailbox-service/gmail.py`). Since 2026-11-29 keywords as labels
  below `Keywords`, and a move to `archive` into All Mail
- **`microsoft` adapter over Graph with OAuth (5.4)**, done: folders,
  list and search, messages, attachments, flags, move, delete, drafts
  and sending, with immutable ids. The project's own app is the
  default, a public client without a secret. An app of the deployment's
  own stays the option. A person signs in in the browser (UI) or with a
  code (UI and API). `MAILBOX_SERVICE_PROVIDERS` names the kinds of
  account a deployment offers. Live-checked in `live/mailbox-service/microsoft.py`
  - decided 2026-09-25: tenant `common` by default, the callback at
    `/ui/oauth/{provider}/callback` (CONCEPT 5.4)
  - decided 2026-10-06: one app per deployment, both ways to sign in
    offered, the kinds of account in `MAILBOX_SERVICE_PROVIDERS`
    (CONCEPT 5.4)
- **Gmail history in the worker**, built: `history.list` since a
  history id, polled
- **Users, roles and rights: the changes of
  [PERMISSIONS.md](../mailbox-service/PERMISSIONS.md) section 8**, decided 2026-10-05,
  done: the last administrator stays (8.3), service rights apart from
  grants and `users.read` (8.1, 8.2), sending limits in `/v1/me` and
  grants that expire (8.8, 8.4), role templates (8.7), the grant
  constraint `folders` (8.5), the audit of administration (8.6) on its
  own branch. `identities` (8.5) waits for identities in the account
  model
- **`jmap` adapter for Fastmail and JMAP servers (5.6)**, decided
  2026-10-06, done: a password or an API token, sending through JMAP,
  changes since a state and push through the event source. Discovery
  asks `/.well-known/jmap` and SRV, JMAP before IMAP. Checked against
  Stalwart (`live/mailbox-service/jmap.py`)
- **The API and the UI show the same data**, decided 2026-10-06, done:
  the UI's filters of sends, users, accounts and webhooks at the API with
  the same query names, a user's sign-in to the UI in `UserInfo`,
  keywords in the UI, and `GET /v1/status` with `get_status` in
  `accounts.read`
- **Paging for the lists that answered everything at once (6.6)**,
  decided 2026-10-06, done: accounts and users, in the API and the UI,
  with one generic pager for lists held whole. Roles, tokens, webhooks
  and folders stay one list
- **The worker takes up an account at once (6.5)**, decided 2026-10-06,
  done: connected, changed or verified, it is synced and watched
  without waiting for the next round
- **`pop3` adapter (5.2)**, decided 2026-10-06, done: one inbox, read
  and deleted for good, polled by the sync. Accounts and `/v1/me` name
  their capabilities, the UI and the MCP server go by them. Discovery
  offers POP3 only where no IMAP is
- **Settings and data in the folders of the operating system, for a
  service installed without the repository (7.4)**, decided 2026-10-06,
  done: `%LOCALAPPDATA%` on Windows, `~/.config` and `~/.local/share`
  on Linux (`platformdirs`). A file named with `--env-file` and the
  repository's folders stay first, `paths` names what applies. The key
  file never in the data folder (7.3). The MCP server reads an optional
  `.env` alike
- **Hardening before 0.3.0**, decided 2026-10-07, done: a change and its
  audit record in one transaction (AUDIT.md 4), backups in blocks of
  1 MiB as format 2 (7.8), line breaks refused before the IMAP, POP3 and
  SMTP commands and kept out of the log, the address, hosts and display
  name of an account checked, the worker's notes of a deleted account
  dropped, and every broad `except` checked by a test
- **A second factor for the UI sign-in, TOTP with recovery codes
  ([AUTHENTICATION.md](../mailbox-service/AUTHENTICATION.md))**, decided 2026-10-09, done:
  schemas 18 and 19, the code after the password, up to ten named devices on
  the page Second factor with a QR code, added, renamed and removed by
  the owner, removed by a user with `users.manage` and all at once by
  `users reset-second-factor` on the host, the devices in the API.
  Live-checked in `live/mailbox-service/ui.py`. Decided 2026-10-09: several devices
  per user, a further one and new recovery codes after a code, one set
  of recovery codes, the second factor a frame and TOTP its first
  method
- **The UI rework of 2026-10 ([UI.md](../mailbox-service/UI.md) 10)**, decided 2026-10-09,
  done: an icon sprite of its own, dialogs before a change, copy
  buttons beside every secret shown once, the sidebar folding to icons,
  the Status page gone into the overview and the Accounts list, actions
  in the row of a list, the user page in tabs with the grant editor in
  lines, and webhooks changeable (`update_webhook`,
  `renew_webhook_secret`). Live-checked in `live/mailbox-service/ui.py`
- **The layout of the code ([REFACTORING.md](../REFACTORING.md),
  [ARCHITECTURE.md](../mailbox-service/ARCHITECTURE.md))**, done: the domain and the data
  layer in packages by area, the change feed as typed classes like the
  activities, `assembly/` and `cli/`, the adapters in parts behind one
  protocol per ability, the code written twice merged into helpers,
  the MCP server's tools one module per kind, the client's endpoints
  one module per resource, the limits on the size of the code, and the
  tests in folders like the source
- **Threads (6.3)**, decided 2026-10-12, done: IMAP
  messages carry the `thread_id` the index keeps, built across folders
  from `Message-ID`, `In-Reply-To` and `References`. Gmail, JMAP and
  Microsoft read their own. `GET .../threads` (`list_threads`) and
  `GET .../threads/{thread_id}` (`get_thread`) in `mail.read`, both on
  the Python client, the MCP tool `get_thread`, and in the UI a folder
  listed by conversations, the page of a conversation and the card of
  the others below a message
- **A link to an attachment for another service (6.3)**, decided
  2026-10-15, done: `share_attachment` in the API, the client and the
  MCP server, the group `mail.share`, and `GET /v1/links/{secret}`,
  which hands the file out once, without a token
- **The sender check of a message (6.3)**, decided 2026-11-18, done:
  `sender_check` from the receiving server's `Authentication-Results`,
  in the API, the client, the MCP server and the UI, for every kind of
  account. For IMAP, POP3 and JMAP a person names the receiving server
  in `settings.authserv_id`. `GET /v1/accounts/{account_id}/server-names`
  and **Look in the mailbox** on the account page list the names of the
  newest ten mails, with how often each is on top. Live-checked in
  `live/mailbox-service/smoke.py`
- **Passkeys, the second method of the second factor
  ([AUTHENTICATION.md](../mailbox-service/AUTHENTICATION.md) 3.2)**, decided 2026-11-18,
  done: schema 23, WebAuthn with `fido2` behind
  `data/secrets/passkeys.py`, a passkey after the password and in place
  of a code, the card Passkeys, `remove_passkey` in the API and both
  clients. Checked in Chromium by the browser suite, with its virtual
  authenticator
- **Metrics for Prometheus (6.1)**, decided 2026-11-22, done:
  `GET /v1/metrics` with `get_metrics`, a right of the service in the
  group `metrics`, on unless `MAILBOX_SERVICE_METRICS=false`. An account
  by its id, provider and status, never its address or the text of an
  error. Not in the MCP server
- **The outbox (6.4)**, decided 2026-11-25, done: a send put in with
  `outbox` or `send_at` waits as a draft in the drafts folder and is sent
  in the background, tried again for 48 hours, never twice when its
  outcome is unclear, not at all when its draft changed. In the service,
  the client, the MCP server and the UI: the API, the runner, the audit
  of sends, the webhooks, status and metrics, the tools, Put in outbox
  and Send at in the mail form, the Outbox page. Live-checked in
  `live/mailbox-service/outbox.py`, the stable digest of a Microsoft
  draft in `live/mailbox-service/microsoft.py --outbox-draft`
- **The storage on SQLAlchemy Core, with PostgreSQL beside SQLite (7.8,
  9)**, decided 2026-11-25, done: the repositories on SQLAlchemy Core,
  the steps of the schema from 26 on as revisions of Alembic, the
  logical export and backup format 3, PostgreSQL 19 as the storage of
  the service with its settings, `503` with `service_unavailable` while
  the database is away, backup and restore on it, `storage move`
  between the two, and the profile `postgres` of the production compose
  file. Checked by the suite against PostgreSQL in the CI. Its live
  check: `live/mailbox-service/postgres.py`
- **Summaries of several messages by id**, done 2026-11-30:
  `POST /v1/accounts/{account_id}/messages/summaries`, up to 100 ids in
  one request, in both clients. The agents' cockpit and `report` read
  their rows with it. Live-checked in `live/mailbox-service/imap.py`
- **Nothing from another host (6.8)**, decided 2026-12-04, done: the
  page `/docs` is the service's own, with Swagger UI from a pinned copy
  the service serves itself, and `/redoc` is gone. Since 0.17.0 the
  page is `/ui/docs`, behind the sign-in, and `/docs` leads there. No page of the
  service loads a script, a stylesheet, a font or an image from
  elsewhere, held by `tests/test_no_other_host.py`
- **The times of the UI in the person's zone (UI 3)**, done 2026-12-12:
  every page shows and reads its times in the zone the person chose on
  the page Time zone, else in the browser's, else in UTC, the zone kept
  with the user by schema 27. Checked in the browser suite with a
  browser of a zone of its own
- **The state on the pages that exist (UI 5, 6.5)**, done 2026-12-15:
  the Accounts list names the sends of each account, the Service card
  of the overview the figures of the whole service to those with
  `metrics`. Both reload their state every 30 seconds, not while the
  tab is hidden, and the reload does not keep a session alive. Checked
  in the browser suite in three browsers
- **A direct send on record before it goes out (6.4, 7.5)**, decided
  2026-12-17, done: its record in the audit of sends is `sending`
  before the provider is called and counts against the send limit. A
  service that starts alone on its database turns those left into
  `unknown`. An `Idempotency-Key` of a direct send points at the
  record, so a retry after an outcome that cannot be told sends
  nothing. Schema 28
- **The settings that apply (7.10)**, decided 2026-12-20, stage 1
  done: `GET /v1/settings`, `get_settings` in the client, `settings
  list` and the page Settings show the settings read while the service
  runs, where each comes from, and of a secret only whether it is set.
  A right of its own, `settings.manage`. Stage 2 store done: the
  settings of connected apps change while the service runs, kept in
  the database once it is their source, a new installation from its
  first start, an older one after `settings import`. `settings set`,
  `unset`, `import` and `use-file` on the host, the audit with the
  value before and after. Schema 30. Stage 2 page done: the page
  Settings changes them, each change confirmed with the password once
  more, and each entry of the register says whether it is shown,
  changeable and confirmed. Stage 3 page done: nine groups by subject,
  each with a description, folded on the page, and a search there.
  Stage 3 sign-in and requests done: the thirteen settings of the
  sessions, the sign-in lockout, the request limits, autodiscovery,
  links and threads change while the service runs, each read when it is
  used, and the page sets a number. Stage 3 retention and delivery
  done: the days changes and audit records are kept, the hours of the
  outbox, the attempts, pauses and timeout of webhooks, the kinds of
  account, the ISPDB and the level of the log change while the service
  runs, the level at once for the whole process. Stage 3 sync done: the
  interval and the watching of the sync worker and the pace towards an
  IMAP server change while the service runs, 0 switches the syncing off
  and a number on again. The page saved at once, decided 2026-12-21,
  done: one form for every setting changed there, one Save with one
  proof, the values typed kept and marked after a refusal. The apps
  of the providers done: the app of Microsoft and the client of Google,
  each with its client id and its secret, for Microsoft the tenant,
  change while the service runs, in a dialog of the page Settings and
  with `settings app` on the host. The secret is sealed under the data
  key and tried at the provider before it is written. Schema 31
- **Where the MCP server may fetch a file to attach from, per caller
  (7.10)**, decided 2026-12-21, done: the setting `attach_urls` for
  every caller, a list of a user's own kept by an administrator, the
  right `set_own_attach_urls` for a person's own on the tab Settings of
  their page ([PERMISSIONS.md](../mailbox-service/PERMISSIONS.md)),
  `GET /v1/me` answering both together (schema 32). The MCP server's
  programs `passthrough` and `oauth` fetch below them
  ([its roadmap](mailbox-mcp.md))
- **Roles as templates for the rights of a user
  ([PERMISSIONS.md](../mailbox-service/PERMISSIONS.md) 8.7)**, decided
  2026-12-21, done: a grant of a role may name no account and gives
  nothing then. A role whose grants name none is a template, marked on
  the pages, given to nobody, and loaded into the form of a user or of
  a new role as a copy with its accounts left empty. The four templates
  of New role stay. Stored roles to start from are set aside for now
- **A description of a user
  ([concept/users.md](../mailbox-service/concept/users.md))**, decided
  2026-12-22, done: one line of what a user is or is for, in the API
  and the client (schema 33), changed with the name at the top of the
  tab Settings of the user's page, shown under the name in the list
  Users and the Overview, found by the search of the list
- **The UI rework of 2026-12 ([UI.md](../mailbox-service/UI.md) 10)**,
  decided 2026-12-12 to 2026-12-22, done: the times in the zone each
  person chooses, a mail row of two lines with unread mail marked, the
  pages of one account under Accounts, the layout on a phone, the page
  Settings in groups and saved as one form, devices and passkeys of
  the second factor alike, the password, the time zone and the own
  addresses on a tab Settings of the own page, the keyboard and the
  screen reader on every page. Checked in real browsers
  (`packages/mailbox-service/tests/browser/`) and live in
  `live/mailbox-service/ui.py`
- **Connected apps through an authorization server (7.9)**,
  experimental ([EXPERIMENTAL.md](../EXPERIMENTAL.md)), done: the seam,
  Ory Hydra behind it, the settings, a token of a connection at the
  REST API, sign-in and consent in the UI, the connections of a user by
  REST and on the user's page, the server in the status, a test
  authorization server of our own and the whole way once against it,
  `/v1/me` naming the connection, a link to an attachment made by a
  connection and ended with it (schema 29). In operation with a
  production folder of its own: [CONNECT.md](../mailbox-service/CONNECT.md)

## Open

Each planned in the concept:

- Microsoft changes by push, with change-notification subscriptions
  (5.4). The worker polls delta queries today
- the discovery sources 6 to 8: Microsoft's realm, SRV records and
  guessing (5.8)
- the token refresher for SASL XOAUTH2 on IMAP and SMTP (5.1)
- `keys rotate` (7.3) and scheduled backups (7.8)
