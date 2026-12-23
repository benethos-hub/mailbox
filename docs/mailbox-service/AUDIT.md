# The audit of administration

The second of two steps. The first, [LOGGING.md](LOGGING.md), names every
activity the service logs. This one stores those a person caused, so
"who changed what, when" can be answered after the log is gone. It is
the design of
[PERMISSIONS.md 8.6](PERMISSIONS.md#86-an-audit-of-administration) in
full. **Decided 2026-10-05:** it is built, with the answers of
section 6.

## 1. Log and audit

The log is for the operator: everything the service did, in order, for
this process, dropped by the host when it likes. The audit is for
accountability: every action a user took on a record, in the database,
kept for a set time, readable through the API and the UI. Sends have
such an audit already (CONCEPT 7.5, `/v1/sends`). This one covers the
rest of administration.

A rule of the two together: an audited activity is logged too, with the
same fields, from the same place in the code. The log line is the
human form of the record.

## 2. What is audited

Every activity of LOGGING.md section 5 in which a user is the actor and a
record changes hands, and every sign-in. By area:

| Area | Activities (LOGGING.md) | Names |
|---|---|---|
| Sign-in (5.2) | signed in, failed sign-in, wrong code or passkey of the second factor, signed in with a recovery code, a sign-in that ended the oldest session, revoked or expired token presented, token of a connected app refused for another address or a user who may not connect, wrong password or code to confirm a step | `auth.signed_in`, `auth.sign_in_failed`, `auth.code_failed`, `auth.recovery_code_used`, `auth.session_evicted`, `auth.token_refused`, `auth.connection_refused`, `auth.confirm_failed` |
| Users, passwords, tokens, roles (5.3) | user created, changed, deleted. A user a batch refused. UI sign-in taken, given back. Password changed, set, one-time made. Authenticator app (TOTP) added, renamed, removed. Passkey added, renamed, removed. The whole second factor removed, new recovery codes. Token issued, revoked. Role created, replaced, deleted | `users.created`, `users.changed`, `users.change_refused`, `users.deleted`, `users.made_api_user`, `users.sign_in_allowed`, `users.password_changed`, `users.password_set`, `users.totp_added`, `users.totp_renamed`, `users.totp_removed`, `users.passkey_added`, `users.passkey_renamed`, `users.passkey_removed`, `users.factor_removed`, `users.codes_renewed`, `users.token_issued`, `users.token_revoked`, `users.role_created`, `users.role_replaced`, `users.role_deleted` |
| Connected apps (5.2) | an app allowed, not allowed, refused by the service, a user who may not connect. A connection ended, those of a deleted user with it | `connect.made`, `connect.denied`, `connect.app_refused`, `connect.user_refused`, `connect.ended`, `connect.gone_with_user` |
| Accounts and OAuth (5.4) | account connected, changed, verified, removed. Connecting failed. Sign-in with a provider started, finished, failed | `accounts.connected`, `accounts.changed`, `accounts.verified`, `accounts.removed`, `accounts.connect_failed`, `accounts.oauth_started`, `accounts.oauth_finished`, `accounts.oauth_failed` |
| Webhooks (5.7) | webhook created, changed, given a new secret, removed | `webhooks.created`, `webhooks.changed`, `webhooks.secret_renewed`, `webhooks.removed` |
| Links to attachments (5.6) | a link made, a link used, with the address that fetched it, a link handed back when the mail server failed. Never the secret, never the URL | `mailbox.link_shared`, `mailbox.link_used`, `mailbox.link_returned` |
| Rate limits (5.9) | address locked out, name waiting, the codes of a user's app waiting, token or address limited | `auth.locked_out`, `auth.name_braked`, `auth.code_braked`, `http.rate_limited` |
| The rest (5.8) | recovery key shown, service log read, one-time password made on the host | `system.recovery_shown`, `system.log_read`, `users.password_set` |
| Settings (5.8) | a setting changed, set back to its default or taken from the configuration, with the value before and after, a secret as set or not set. The settings imported, the configuration made their source again | `system.setting_changed`, `system.settings_import`, `system.settings_source` |

A test checks that the activities marked `audited` are those named here.

Not audited: what the worker, the dispatcher and the providers do on
their own (sync, IDLE, posts, refreshes, pauses), reads that hand out
nothing secret, and sends, which have their own audit.

## 3. The record

| Field | Content |
|---|---|
| `id` | `evt_` + 64 hex |
| `at` | time, UTC |
| `user_id`, `user_name` | who, the name as it was then |
| `credential` | `token:<id>`, `connect:<app>` for a connected app, `password`, `host` for a CLI command, null for a failed sign-in. A sign-in with a second factor: `password+totp`, `password+recovery`, `password+passkey` |
| `activity` | the activity's name in the log, `<area>.<name>` of LOGGING.md 7.2: `users.token_revoked`, `auth.sign_in_failed` |
| `record` | the id of the record touched: `usr_`, `acc_`, `tok_`, `whk_`, `lnk_`, a role id, the id of a connected app |
| `source` | the client address, null without a request |
| `outcome` | `done`, `refused`, `failed` |
| `detail` | the log line without who and from where: what was done and why, masked, never a secret, never content. A control character stands as its escape, as in the log. Schema 35 writes the NUL of an older record so |

The record keeps no reference to user or account, so it outlives both,
as the send audit does. `user_name` is written for that reason.

## 4. Storage, API, UI

- **Table `activity`**, a migration of its own, indexes on `at`, on
  `(user_id, at)` and on `(record, at)`. **Decided 2026-10-07:** a stored
  change and its record go in one transaction, `ActivityLog.atomic`. A
  record that cannot be written undoes the change, and the caller gets
  the error. The log line follows once the transaction is committed, and
  none is written for a change undone. An activity that changes nothing,
  such as a refused attempt or a page read, keeps its record as before:
  one that cannot be written is logged as `system.not_audited`.
- **Retention**: `MAILBOX_SERVICE_AUDIT_DAYS`, 90 by default, purged as
  the change log is purged, at start, on write and at most once an
  hour. The
  audit of sends keeps its records for the same setting since
  2026-09-29, with `0` for ever.
- **`GET /v1/audit`**: newest first, paged with `next_cursor`, filters
  `user`, `activity` (a name or its area), `record`, `after`,
  `before`. Right `audit` on
  the service, so the group `audit` appears in both lists of
  PERMISSIONS.md 8.1.
- **UI**: a page **Audit** under Service for `audit` in `service`, a list page
  of UI.md 4.1 with the filter bar, and a card **Recent activity** on
  the user's page with that user's newest activities.
- **The log page** stays beside it: the audit does not replace it.

## 5. One place in the code

`ActivityLog.record` of `domain/activity/` (LOGGING.md section 7)
writes the log line of every activity and, for an activity class marked
`audited`, the audit record from the same object. The fields of the
record but `detail` come from the activity's typed fields, not from its
text. Nothing else writes an
audit record, and no route does.

The recorder takes the client address and the credential from `Access`:
`Access.source` and `Access.credential_id`. The CLI commands that
change the database (`users`, `settings`, `keys`, `restore`) record
their activities with `host` as the credential, and so does `backup`.
The audit keeps those of `users` and of `settings`, the ones marked
`audited`.

## 6. Questions answered

- **Decided 2026-10-05:** `audit` in `service` reads the audit: the
  API, the Audit page and the Recent activity card. In a grant `audit`
  stays the audit of sends of accounts.
- **Decided 2026-10-05:** `MAILBOX_SERVICE_AUDIT_DAYS` keeps this audit
  as well, 90 days by default, `0` for ever.
- **Decided 2026-10-05:** a failed sign-in with a name that is no
  user's is stored as "an unknown name", never with what was typed.
- **Decided 2026-10-05:** the page Audit under Service, and the card
  Recent activity on each user's page.
