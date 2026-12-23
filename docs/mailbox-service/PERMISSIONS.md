# Users, roles and rights

One place for the whole model: who may do what, and how that is written
down, checked and shown.
[CONCEPT 7.5](concept/users.md#75-users-permissions-and-authentication) keeps
the record of decisions and the details of credentials. [UI.md](UI.md)
says how the pages look. Sections 1 to 7 say how the rights work.
Section 8 holds what was decided on 2026-10-05 and how it is built. Of
it, only `identities` of 8.5 is not built.

## 1. Principles

1. **Rights belong to users, not to tokens.** A user is a person, the
   MCP server, a script. A token, a password, a second factor are ways
   for the user to prove who it is. Rights are changed in one
   place, credentials come and go.
2. **Default deny.** A user may do what a grant allows, nothing else.
   There are no deny rules: what is not allowed is refused.
3. **The unit of a right is one API operation**, its `operationId`.
   Groups bundle operations so grants stay readable. A grant may name
   groups, single operations or both.
4. **Rights are checked in the domain**, once, for the API, the UI and
   the MCP server alike. The web layer only says who is calling. A page
   of the UI hides what its caller may not use, as a convenience, never
   as the guard: a user without any right who opens a route of the UI
   is refused by the domain, which a test walks over every route
   ([UI.md](UI.md) 8 rule 3).
5. **No escalation.** Whoever hands out rights holds them. A delegated
   administrator can make no one stronger than itself, and can manage
   only users it covers.
6. **What cannot be taken back is its own group.** Sending and deleting
   for good are granted on purpose, never as part of writing.
7. **No existence leak.** An account a user has no right on answers as
   if it did not exist.
8. **Every route names its right.** `x-permission` in the OpenAPI
   document, checked by a test. A new route cannot slip out unguarded.
   `/health` alone has none: it takes no token and tells only that the
   service runs, or, with `503` and `service_unavailable`, that it
   cannot reach its database. `/v1/health` names its version to any
   valid token. The OpenAPI document at `/v1/openapi.json` is not in
   itself and names no right: any valid token reads it. The page of
   the API documentation, `/ui/docs`, asks for a sign-in to the UI.
9. **Someone is always named.** Every call is made by a user, so the
   audit and the log name one.

## 2. Terms

| Term | Meaning | Where |
|---|---|---|
| **Account** | a connected mailbox | `/v1/accounts`, UI Accounts |
| **User** | someone or something that calls the service | `/v1/users`, UI Users |
| **Credential** | how a user proves who it is: a token for the API and the MCP server, a password for the UI | the user's page |
| **Right** | the name of one operation, e.g. `send_message` | the catalogue, `/v1/permissions` |
| **Group** | a named set of rights, e.g. `mail.read` | the catalogue |
| **Grant** | rights on accounts, with constraints: `{accounts, allow, recipients, max_sends_per_day, folders, expires_at}` | part of a user or a role |
| **Service rights** | rights of the service, bound to no account: `{service: [...]}` | part of a user or a role |
| **Role** | a named, reusable set of grants and service rights | `/v1/roles`, UI Roles |
| **Template** | a role with grants that name no account and no right of the service. It gives nothing and nobody holds it: it is loaded | `/v1/roles`, UI Roles |
| **Load** | the grants of a role copied into a form of rights, each without its accounts and without an end, with the role's service rights. Nothing is stored before the form is saved, and no link to the role stays | the pages of a user, New role (8.7) |
| **Constraint** | a narrowing of a grant that changes no right: which recipients, how many sends a day, which folders, until when | part of the grant |
| **Effective rights** | the union of a user's rights and those of its roles | `/v1/me`, the user's page |

## 3. The catalogue

The groups as `domain/rights/permissions.py` holds them:

| Group | Rights | Bound to |
|---|---|---|
| `accounts.read` | `list_accounts`, `get_account`, `get_status` | an account |
| `mail.read` | `list_all_messages`, `list_folders`, `list_messages`, `get_message`, `get_message_summaries`, `get_message_raw`, `get_attachment`, `list_threads`, `get_thread`, `list_changes`, `list_all_changes` | an account |
| `mail.write` | `update_message`, `delete_message` (to the trash, also by a move), `batch_messages`, `create_folder`, `update_folder` | an account |
| `mail.delete` | `delete_message_permanent`, `delete_folder` | an account |
| `drafts` | `list_drafts`, `create_draft`, `update_draft`, `delete_draft` | an account |
| `send` | `send_message`, `send_draft`, `list_outbox`, `get_outbox_job`, `cancel_send` | an account |
| `mail.share` | `share_attachment`: a link to an attachment for another service ([CONCEPT 6.3](concept/api-mail.md#63-messages)), in no template of 8.7 | an account |
| `audit` | `list_sends`, `list_all_sends` | an account |
| `audit` | `list_activity`, the audit of administration (8.6) | the service |
| `accounts.manage` | `update_account`, `delete_account`, `verify_account`, `list_server_names` | an account |
| `accounts.connect` | `discover_account`, `start_device_oauth`, `poll_device_oauth`, `create_account` | the service |
| `webhooks.manage` | `list_webhooks`, `get_webhook`, `create_webhook`, `update_webhook`, `renew_webhook_secret`, `delete_webhook` | the service |
| `metrics` | `get_metrics`: the figures of the service for a monitor ([CONCEPT 6.1](concept/api-mail.md#61-accounts)) | the service |
| `settings.manage` | `get_settings`: the settings the service runs with and where each comes from, never a secret. `change_settings`: the settings changed on the page Settings, the apps of the providers and the import among them, with no route of the API ([CONCEPT 7.10](concept/settings.md#710-the-settings-that-apply)) | the service |
| `attach.own` | `set_own_attach_urls`: the caller's own addresses the MCP server may fetch a file to attach from, read and changed on its page of the UI alone, after the password once more and a code or a passkey with a second factor, with no route of the API. Its holder decides where the machine that fetches reaches | the service |
| `users.read` | `list_users`, `get_user`, `list_tokens`, `list_connections`, `get_second_factor`, `list_roles`, `get_role` | the service |
| `users.manage` | `users.read` and changes to users, their names and descriptions among them, tokens, connected apps, passwords, second factors and roles: twenty rights | the service |
| `admin` | everything, and `show_recovery_key` and `read_service_log`, which nothing else gives | the service |

Two kinds of right, kept in two lists of a user or a role (8.1):

- **Rights on accounts** act on one account. A grant names them in
  `allow`, and names the accounts, `*` for every account, also those
  added later.
- **Rights of the service** act on no account: `accounts.connect`,
  `users.read`, `users.manage`, `webhooks.manage`, `audit`, `metrics`,
  `settings.manage`, `attach.own` and `admin`, or single operations of
  them. They are named in `service`. A name in the wrong list answers `400`.
- `audit` is in both lists. In a grant it reads the sends of the
  accounts, in `service` the audit of administration (8.6).
- Whoever connects an account gets `accounts.manage` on it, unless it
  holds that there already.
- An account removed leaves the grants of users and roles: each grant
  loses its id, a grant with no account left goes, and `*` stays.
- `list_server_names` reads the newest mails of the inbox for choosing a
  setting, and needs `update_account` as well: the service checks both.
- A forward passes on no more than the caller may read: beside
  `get_message` it needs `get_attachment` where the original has
  attachments, and `get_message_raw` where it goes as a whole
  (2026-12-23).
- The outbox of an account: whoever may send from it sees and cancels
  the sends they queued there, whoever may audit its sends
  (`list_sends`) sees every one, and whoever may change the account
  (`update_account`) sees and cancels every one.

Three operations are open to every user: `get_health`, `get_me` and
`list_permissions`.
A fourth operation takes no token at all: `get_linked_attachment`, whose secret is
the credential. Its `x-permission` is `link`, and it acts with the
rights of the token that made the link, `get_attachment` and
`share_attachment`, as they are when it is used. `/health` takes no
token either and names no right.

## 4. How a right is resolved

- **Effective rights** are the union of the user's grants and service
  rights and those of its roles. A role is a name for grants, nothing more. A right
  unknown to the catalogue, for example one renamed since the grant was
  written, grants nothing and is logged. It never locks anyone out.
- **A grant without an account gives nothing.** A grant of a user names
  an account or `*`. One of a role may name none. Where a user holds the
  role, such a grant adds no right, no sending limit and no folder. A
  role whose grants all name none and that holds no right of the
  service is a template (8.7).
- **Per request**: credential, then user, then the route's right and the
  account from the path against the effective rights. A batch is checked
  per action: `batch_messages` and the right of the single action. A
  move into the trash or a folder below it, with `update_message` or a
  batch, needs `delete_message` as well, and where the grants narrow it
  to folders, on the folder of the message, as `DELETE` does. Moving a
  folder below the trash with `update_folder` needs `delete_message` on
  that folder in the same way. Out of the trash and into junk need
  `update_message` alone. No change puts a message into the drafts
  folder, so the draft operations reach drafts alone.
- **Cross-account operations filter.** `list_accounts`, `/v1/messages`,
  `/v1/changes` and the UI's mail page show the accounts the user has a
  right on, and leave the others out.
- **Folders.** Where every grant that allows an operation on mail names
  `folders`, the call keeps to them: folders listed and their
  subfolders, by role, name or id. On an IMAP server that keeps every
  folder below the inbox (`INBOX.Sent`), the folders right below it are
  at the top, as mail clients show them. A message or folder outside answers
  `404`, a move or a new folder outside answers `403`. Lists, the change
  feed and webhooks leave out what is outside. A change keeps the folder
  it happened in. A deletion whose folder is unknown, made before the
  folder was kept or in an account without an index, goes to everyone
  who may read the account: it names an id and nothing else.
- **Not seen, not there.** An account outside every grant answers `404`.
  An account inside a grant, but without the right asked for, answers
  `403` and names the missing right.
- **`/v1/me`** answers who the caller is, every account it may act on
  with the operations there and the limits of each grant that allows
  sending, with the sends left, the operations of the service, and a
  warning per account the caller may read mail in and send it anywhere
  from. The MCP server builds its tools from it. The UI's overview and
  user page show the same in words.

## 5. Delegation

A user with `users.manage` administers users, and the model keeps that
from becoming a way up:

- **Hands out only what it holds.** Every grant given, directly or
  through a role, must be covered by the giver's own effective rights, on
  the same accounts. A send right is covered only by a send right of the
  giver with recipients and a limit at least as narrow. A grant of the
  giver narrowed to `folders` covers an operation on mail only in those
  folders. A grant of the giver that expires covers only a grant that
  expires no later.
- **Manages only whom it covers.** Changing, deleting, giving a token or
  a password to a user needs the giver to cover that user's effective
  rights. A token or a password for another user means signing in as
  that user, so it is bound by the same rule.
  Listing a user's tokens and connected apps, and ending a connection,
  is bound by it as well. A caller that does not cover a user sees the
  user's page without its tokens and connected apps and without a
  button to change it.
- **A role is changed only by someone who covers it** and every user
  who holds it, since every holder gains what is added and loses what is
  taken. A role in use cannot be deleted, and does not become a
  template: both answer `409` and name its users.
- **A template is not given.** Creating or changing a user with one
  answers `409`, through the API, on the pages and in the batch of the
  list Users. An account removed can still leave a role in use a
  template. Its users keep it until it is taken away, and the pages
  show it to them alone.
- **Nobody locks itself out.** A user cannot delete or disable itself
  and cannot take its own UI sign-in.
- **The recovery key and the service log are `admin` only**, the key
  after the password again, and the second factor for a user with one.

## 6. Credentials and kinds of user

- **API users** hold tokens. A token carries its user's rights, no more
  and no less. A device gets a token of its own, revoked on its own.
- **UI users** sign in with a password. The switch `ui_sign_in` says
  whether a user may sign in to the UI at all. A new user is an API user
  unless the switch is set. Off means no password, no session, and a
  sign-in that answers as a wrong password does.
- **Both** is a person who also runs a script or the MCP server under
  their own name. The audit then names the token.
- **Connected apps** work as their user, through the token an
  authorization server gave them ([CONCEPT 7.9](concept/connect.md)). A
  user lists and ends its own without a right, another user's with
  `list_connections` and `end_connection`. A connected app makes no way
  to sign in and removes none, for any user, its own included: no API
  token, no password, no second factor or device of it removed
  (`create_token`, `set_password`, `remove_second_factor`,
  `remove_totp_device`, `remove_passkey` answer `403`, and so does
  `update_user` with `ui_sign_in: false`, which deletes the password and
  the second factor). It makes no webhook and changes none
  (`create_webhook`, `update_webhook`, `renew_webhook_secret` answer
  `403`), since a webhook belongs to its user and would go on posting. So
  no way to sign in and no webhook it had a hand in outlives its
  connection. And it neither reads nor changes the settings of the
  service (`get_settings` and `change_settings` answer `403`). What it
  changed otherwise stays, a user it deleted as well.
- **Disabled** ends every credential at once. Rights changes count from
  the next request.
- A second factor for UI users, TOTP since 2026-10-09 and passkeys
  since 2026-11-18 ([AUTHENTICATION.md](AUTHENTICATION.md)). Later
  OAuth client credentials for machines (IDEAS). New credential kinds, the same
  rights.

## 7. Where the model shows

- **API**: `x-permission` on every operation, `/v1/me`,
  `/v1/permissions`, the user and role resources, `403` naming the right.
- **UI**: the editor with the service rights as tick boxes and single
  rights in a text field, and a line per grant as it reads. Its pencil
  unfolds the grant's fields: accounts as tick boxes, groups as tick
  boxes with their rights as a hint, single rights in a text field,
  recipients, the daily limit, the folders and "Valid until". Its bin
  marks it removed until Save. The user's page shows on its tab Rights
  the effective rights per account, the sending limits and the warning
  "reads and sends anywhere". The Users list disables, enables, gives
  or takes a role of the ticked users, each within the caller's rights,
  all of them or none, and names those it could not change. Pages and buttons appear only
  for those with the right.
- **MCP server**: at start and while it runs `/v1/me` decides which
  tools exist, but `server_status`, which the server offers whatever
  the token may do.
  `list_accounts` names the limits on sending per account, and warns of
  an account where the token may read mail and send it anywhere, since a
  mail with injected instructions could carry data out through it.
- **Audit**: sends in the database (`/v1/accounts/{id}/sends`,
  `/v1/sends`, UI Sends). Sign-ins and changes to users, roles, tokens,
  passwords, accounts and webhooks in the audit of administration
  (`/v1/audit`, UI Audit and the card Recent activity, 8.6), and in the
  service log.

## 8. The changes of 2026-10-05

**Decided 2026-10-05:** 8.1 to 8.5, 8.7 and 8.8, with the answers of
section 10. 8.6 followed on its own, with the answers of AUDIT.md
section 7. All of it is built but `identities` of 8.5.

### 8.1 Service rights leave the grant

A user and a role have two lists.

```json
{
  "id": "usr_7f3a",
  "name": "Operator",
  "roles": [],
  "service": ["accounts.connect", "webhooks.manage"],
  "grants": [
    {"accounts": ["*"], "allow": ["accounts.read", "accounts.manage", "mail.read"]}
  ]
}
```

- `service` names service rights: `users.read` and `users.manage` (8.2),
  `webhooks.manage`, `accounts.connect`, `audit` (8.6), `metrics`,
  `settings.manage`, `attach.own` and `admin`. No
  accounts, no constraints.
- `grants` names account-bound rights. `accounts.manage` holds
  `update_account`, `delete_account`, `verify_account`,
  `list_server_names` and signing in again, all about one account.
- `accounts.connect` holds `discover_account`, `create_account`,
  `start_device_oauth` and `poll_device_oauth`. The sign-in in a browser
  is the UI's and needs `create_account` or `update_account`:
  `start_oauth` went with its route on 2026-10-07. Whoever connects an
  account gets `accounts.manage` on it, and nothing else, so it can
  verify and remove what it connected. Mail rights on it are given as on
  any account. **Decided 2026-10-05.**
- `admin` in `service` means every right. **Decided 2026-10-05:** a
  request that names a service right or `admin` in a grant's `allow`
  answers `400` and says it belongs in `service`. Nothing is rewritten
  silently.
- Migration 15 moved the service rights of stored grants to `service`,
  and gave `accounts.connect` to a grant with `*` and `accounts.manage`.
  Nobody lost a right.
- API: `service` on the user and the role, in `POST`, `PATCH` and `PUT`.
  `/v1/me` lists them under `operations`. UI: the editor has **Service
  rights** with one tick box per right, above the grants. MCP server:
  it reads `/v1/me`.

### 8.2 `users.manage` splits in two

Reading who exists and giving someone a token are far apart. A support
person, a dashboard or an audit script should see users, roles and
tokens without being able to create any. The tokens of a user it sees
only where it covers that user (section 5). Every user reads itself
without it: what it may do through `/v1/me`, and in the UI its own
page, with its password, time zone and addresses on the tab Settings
(2026-12-21).

| Group | Rights |
|---|---|
| `users.read` | `list_users`, `get_user`, `list_tokens`, `list_connections`, `get_second_factor`, `list_roles`, `get_role` |
| `users.manage` | `users.read` and `create_user`, `update_user`, `delete_user`, `create_token`, `revoke_token`, `end_connection`, `set_password`, `remove_second_factor`, `remove_totp_device`, `remove_passkey`, `create_role`, `replace_role`, `delete_role` |

### 8.3 The last administrator stays

The service refuses a change that would leave no enabled user with
`admin` and `ui_sign_in`, with `409` and a message that says so. The
host command `users set-password` stays as the last resort. **Decided
2026-10-05:** refused, not allowed with a warning.

### 8.4 A grant can expire

`expires_at` on a grant, null for never. An expired grant grants
nothing, and the user's page shows it as expired until someone removes
it. Made for trying the MCP server on an account for a week, or a
contractor's script for a month, without a reminder to take the right
away. The token's own `expires_at` stays: the one ends the credential,
the other the right. A token's `expires_at` lies at most 3650 days, ten
years, ahead (`MAX_TOKEN_DAYS` in `domain/auth/tokens.py`), the same
over the API and the UI, or is null for a token without an end.

### 8.5 Two more constraints

`recipients` names whom a grant may send to: an address, `*@domain` or
`*`. Left out, it sends to anyone. An empty list is refused for a grant
given now (2026-12-22): it would send to nobody, and an editor that shows
it as an empty field would turn it into anyone. One stored before stays
as it is, and the editor says so. A grant holds at most 1,000 accounts,
200 rights, 100 recipients and 100 folders. A stored entry the rules
refuse, from an earlier version, is left out when it is read, never so
that the grant gives more, and the log names the user or the role once.

Both narrow a grant and are checked in the domain, as `recipients` is:

- **`folders`**: a list of folder roles or names the grant reaches, null
  for every folder. `mail.read` with `folders: ["inbox", "Invoices"]`
  lists and reads there and nowhere else. `mail.write` with folders
  moves only between them. A change that replaces a message's folders is
  refused where the message also lies in a folder outside them.
  **Decided 2026-10-05:** a listed folder includes its subfolders, so
  `Invoices` covers `Invoices/2026`. The folder with the role `all`
  covers every folder but the trash and junk, as it lists them. A
  grant with folders lists `all` and sees there what its folders hold.
  Deleting to the trash stays allowed
  under `mail.write` with folders. Reading the trash needs it in the
  list. Deleting for good stays a right of its own.
- **`identities`**: which sender identities of an account a send may use,
  null for every one (IDEAS). Waits for identities in the account model.
  **Decided 2026-10-05:** not built now.

A constraint applies per grant: a call passes when one grant
that allows it accepts everything about the call.

### 8.6 An audit of administration

Sign-ins and changes to users, roles, tokens, passwords, accounts and
webhooks are kept in the table `activity`: time, user, credential,
activity, the record touched, the client address and the outcome. Never
a secret, never content. The design in full is [AUDIT.md](AUDIT.md). The
activities are those of [LOGGING.md](LOGGING.md) section 5.

- `GET /v1/audit`, right `audit` on the service (a service right, so
  `audit` appears in both lists), paged newest first, filters by user,
  activity (a name or its area), record, and time with `after` and
  `before`.
- UI: a card **Recent activity** on the user's page, its tab Activity,
  with its own activities, and a page **Audit** under Service, both for
  `audit` in `service`.
- Kept for `MAILBOX_SERVICE_AUDIT_DAYS` days, 90 by default. The
  setting exists since 0.2.0 for the audit of sends.

### 8.7 Roles to start from

Most deployments need the same four roles. The UI's **New role** page
offers them as templates, not stored until saved and changed at will:

| Template | Grants |
|---|---|
| Reader | `mail.read` on chosen accounts |
| Agent | `mail.read`, `mail.write`, `drafts` on chosen accounts. What the MCP server needs to sort and draft, without sending |
| Sender | `send` with `recipients` required and a daily limit, on chosen accounts |
| Operator | `accounts.read`, `accounts.manage`, `audit` on every account, `accounts.connect` and `webhooks.manage` in service |

The four need nothing of the API: each is a filled form of the code.
**Decided 2026-10-05:** these four, the second named Agent. The Operator
has `accounts.read` since 2026-12-23: without it a user saw no account
to manage. A role made from the template before stays as it is.

**A role loads as well.** New role, New user and the page of a user
offer every role the caller sees under **From a role**, right of **Add
a grant**, with the button **Import**. A load
copies the role's grants into the form as further rows, with their
single rights, sends per day, folders and recipients, each without its
accounts and without an end, and ticks the role's service rights. What
the form held stays. A folder named by its name or id fits the account
it was named for, so the page asks to check it. A grant that sends and
came by a load names its recipients before the form is saved. The load
is a post of the form: it stores nothing and asks no proof, and the
form's own button goes the way it goes without it. In a user's form a
loaded grant gets its accounts before Save. In a new role it may stay
without one, and the role is then a template. The four of the code are
offered on New role alone, in its card **Start from** with **Empty
form**. A template adds its grants to the form as an import does, with
their accounts and unmarked, keeps what was typed and gives its name
only where none was typed. Empty form asks first while something was
typed. A stored role is imported under Grants, not started from
there. Each template is one line of text, its name and after the colon
what it gives, so on a phone it wraps as a sentence and never before
the colon.

**Decided 2026-12-21:** a role is loaded into the rights of a user as a
copy with its accounts left empty, and roles stay as they are. A grant
of a role may name no account and gives nothing then. A role whose
grants name none is marked as a template, is no tick among the roles of
a user, and is held by nobody: a role in use does not become one, and
one is not given, through the API either. The four templates of the
code stay as they are.

### 8.8 `/v1/me` names the sending limits

Per account the caller may send from, the recipients and the daily
limit of each grant that allows it, and how many sends are left today.
The MCP server tells the model before it tries, and the UI's overview
shows the person what its own token may send.
**Decided 2026-10-05:** the MCP server's `list_accounts` names the limits
and the warning about reading and sending anywhere, so the model knows
them before it sends.

## 10. Questions answered

- **Decided 2026-10-05:** the creator of an account gets
  `accounts.manage` on it (8.1).
- **Decided 2026-10-05:** a change that would leave no administrator is
  refused (8.3).
- **Decided 2026-10-05:** four templates, Reader, Agent, Sender and
  Operator (8.7).
- **Decided 2026-10-05:** grants per user stay beside roles.
- **Decided 2026-12-21:** roles load into the rights of a user as
  templates, and nobody holds a template (8.7).
- **Decided 2026-10-05:** 8.1 to 8.5, 8.7 and 8.8 on one branch, 8.6 on
  a branch of its own.
- **Decided 2026-10-05:** the audit of 8.6 keeps its records 90 days
  by default, its page is under Service, and `audit` in `service` reads
  it. The rest of its answers are in [AUDIT.md](AUDIT.md) section 6.
