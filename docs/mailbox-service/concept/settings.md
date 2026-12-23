# Concept: the settings that apply

Part of the [concept](../CONCEPT.md): section 7.10.

## 7.10 The settings that apply

The service reads its settings at the start: from the environment and
from its settings file (7.4 names where that file is). What applies can
be looked at, by someone with the right to it, without a look at the
host. Since 2026-12-20 the settings of the nine groups below change
while the service runs, once the database is their source, but for the
public address and the authorization server. Those two and the
settings the process needs at its start change in the environment or
the settings file and with a restart.

### Where to see them

- `GET /v1/settings` answers the settings in groups, each with its
  value and where it comes from. `get_settings` in the Python client
  reads it in both clients.
- The page **Settings** of the UI shows them, a card per group that
  folds, searches them, and changes those that change while the
  service runs
  ([UI 6.5](../ui/workflows.md#65-the-state-of-the-service-and-the-recovery-key)).
- `benethos-mailbox-service settings list` prints the same on the host,
  for the settings file that `--env-file` names or that the service
  would find.

### The groups

Nine groups, by subject (2026-12-20). Each has a title and a
description of a sentence, which the answer and the page show.

| Group | Title | What it holds |
|---|---|---|
| `sign_in` | Sign-in and sessions | the sessions of the UI, the lockout of the sign-in |
| `requests` | Request limits | the requests a minute with and without a credential, autodiscovery a minute |
| `mail` | Reading and sharing mail | links to attachments, the size of a thread |
| `retention` | Retention | how long changes and audit records are kept |
| `delivery` | Sending and webhooks | how long the outbox tries, the retries and the timeout of webhooks, the addresses a file to attach may be fetched from |
| `sync` | Sync with the mail servers | the sync worker, the pace towards an IMAP server |
| `accounts` | Connecting accounts | the kinds of account, the ISPDB, the client ids, the secrets and the tenant of Microsoft and Google |
| `connect` | Connected apps | the hosts a sign-in may go back to, the loopback, the second factor, the MCP servers whose tokens are taken |
| `installation` | This installation | the level of the log, the public address and the authorization server of connected apps, the last two read at the start and shown |

Each setting names:

- `name` and `variable`: the setting and the variable of the
  environment that sets it.
- `label` and `help`: what it sets, in a few words and in a line.
- `type`: `integer`, `number`, `boolean`, `text`, `list` or `secret`.
- `value`: the value that applies.
- `set`: for a secret, whether the secret or the file it is read from
  is given. True for every other setting.
- `origin`: `default`, `outside` when the environment or the settings
  file names it, or `changed` when it was changed while the service
  runs. The command line tells the environment and the file apart and
  names the path of the file.
- `changeable`: whether it can be changed while the service runs.
- `at_start`: whether it is read at the start alone.
- `configured`: the value the configuration names, where another one
  applies.
- `fixed`: for the MCP instances, the entries the configuration names.
- `minimum`, `exclusive_minimum`, `maximum` and `choices`, where the
  setting has them.

### What is never shown

- **A secret** says whether it is set. Its value and the path of its
  file are in no answer and no line.
- **The settings read at the start alone** are in no answer but two,
  the public address and the authorization server: what the
  process needs before it reads its database and what binds it to its
  machine. The address and the port, the public address and the
  proxies, the format of the log, the data folder, the storage and
  everything of the database server, the key provider, the key file
  and the master key, the hosts that may resolve to private addresses,
  the watchers of the sync worker, the metrics, the password hashes at
  once, and where the authorization server of connected apps is and
  whether that address may be plain http. The command line counts
  them.

### Who sees them

`get_settings` and `change_settings`, in the group `settings.manage`,
are rights of the service. `admin` holds them. `change_settings` has no
route of the API: settings are changed on the page and on the command
line of the host. A caller that came through a connected app is
refused, whatever its user holds. Reading the settings is not in the
audit of administration, a change is.

### Where the changeable settings come from

The model, set on 2026-12-20:

1. **The source.** One mark of the installation says where the
   changeable settings come from: the database, or the configuration
   (the environment and the settings file, one word for both).
2. **A new installation** has the database as the source from its
   first start. An installation made before, one that had a user when
   its database came to the schema with the settings, keeps the
   configuration until its settings are imported. `settings list`
   names the source in its first line, the page Settings in its head.
3. **Which settings the database rules:** those whose entry in the
   register is changeable, which is every setting of the nine groups
   but `public_url` and `connect_server`. Every other setting comes
   from the configuration whatever the mark says.
4. **What applies,** with the database as the source: the stored
   value, or the default when none is stored. The configuration is not
   read for it, but for the MCP instances.
5. **The MCP instances add to the configuration:** the entries the
   configuration names, in its order, then the entries added, without
   doubles. The first part cannot be removed while the service runs.
6. **Taken once.** At the start of `serve`, a changeable setting that
   has no row yet gets one: the value the configuration names, or "the
   default applies". A setting a later version makes changeable is
   taken so at its first start. A setting the configuration names with another
   value than the one that applies gets a warning in the log, its name
   alone.
7. **The import** makes the database the source and takes every
   changeable setting the configuration names. Where a row holds
   another value, or one this version cannot read, it names the setting
   and changes nothing without the word to overwrite. It never writes a
   file. What the start takes and what the import takes is held to the
   checks together with the rows that stay, before anything is written.
8. **The way back** makes the configuration the source again. The rows
   stay. It prints the line a settings file needs for every setting
   whose value changes by it, and names each row it cannot read. A
   running service goes back to the configuration it read at its
   start, within seconds. The printed lines apply once they stand in
   the settings file and the service is started again.
9. **Back to the default** keeps the row as "the default applies", so a
   default a later version changes arrives. For the MCP instances it
   removes every added entry.
10. **The same checks** as at the start, with the same messages. A
    change is worked out from the newest state and refused where another
    one was written meanwhile, so two at once never store values that
    contradict each other. What holds for a number and for a list: "The
    rules of a value" below. The file of the database password is read
    at the start alone: what stands in it later refuses no change.
11. **At once.** A change through the running service applies to the
    next request. A change from the command line beside it is seen
    within 5 seconds. A row this version cannot read, or a database
    away, keeps the state that applied, and the log names the setting.
    The service never falls back to the defaults or to the
    configuration by itself. A start on such a row stops and names it.
    A command goes on without the row, so `settings unset NAME` or
    `settings set NAME VALUE` mends it, and `settings list` marks it.
    While the days of a retention cannot be read, a command removes no
    record (2026-12-22). Of two values that contradict each other
    neither is read.
12. **The audit** keeps who changed which setting, with the value
    before and after. The log line names the setting alone.

### The rules of a value

- **Every number has a largest value** (2026-12-22): 36,500 days,
  87,600 hours, 525,600 minutes, 31,536,000 seconds, 1,000,000 for what
  is counted and for a rate. A larger one overflowed where a time was
  made of it. The page and the API name it with the rule of the setting.
  One stored before is a row this version cannot read.
- **A list names an entry once.** A change that names one twice is
  refused, on the page and on the host. In the configuration it counts
  once.
- **A number that is not finite**, inf, nan or one too large to hold,
  is refused from every source, the environment, the settings file,
  `settings import` and the page (2026-12-22). One stored before this
  rule is a row this version cannot read, as in point 11: a start on
  it stops and names it with `settings unset NAME` as the way out.

### The apps of the providers

The app of Microsoft and the client of Google are settings of the
database as well: the client id, the secret and, for Microsoft, who
may sign in.

- **One step.** The settings of one app change together and are held
  to the checks as a whole. A setting not named stays. A new client id
  takes no secret of the app before, as a secret belongs to its app.
  The secret of the same app and the tenant change alone.
- **The secret** is sealed under the master key, in a table of its
  own beside its row, which holds no value. It is never shown and
  never comes as an argument of a command. The audit records it as set
  or not set.
- **Taken** at the start of a new installation and by the import, its
  secret read from its file or the environment. The answer names the
  variable or the file that still holds it, to remove it there. The
  service edits no file.
- **Before the keys exist** an app with a secret cannot be sealed. It
  stays with the configuration and is not changeable until a start
  with keys takes it.
- **A sealed secret the keys cannot open** is a row this version
  cannot read, as in point 11. A start on it stops and names it. It is
  never read as no secret.
- **An app with one setting that cannot be read** is unread as a whole
  (2026-12-22). A change that names a part of it is refused, as the rest
  would be written over with what stands in for it. It is mended by
  `settings app NAME` with every setting of the app, or removed with
  `settings app NAME --remove`.
- **A new secret is tried first,** on the page and on the host, for the
  same client id: one refresh of one account of the provider that is
  connected and does not wait for a new sign-in, with the app as the
  change makes it, through the account's own path, so a refresh token
  the provider rotates is kept. A secret the provider refuses as the
  app's (`invalid_client`, `unauthorized_client`) is not written, and
  the answer says so. An account with trouble of its own
  (`invalid_grant`) keeps its status, and the secret is written. It is
  no gate on the provider: without an account to try it on, for a new
  client id, or when the provider does not answer, the secret is
  written and the answer says that it was not tried.

### When a change applies

A run sees one state, and a change reaches the next run. A run is a
request of the API or of the UI, a round of a background loop with the
pause after it, or a command on the host. A watcher that waits for a
server to report a change outlives the round that started it: each of
its waits and each sync after one is a run of its own. A run takes the newest state of
the settings when it starts and holds it to its end, whatever is
changed meanwhile, so nothing that runs gets another setting in the
middle. Each change is one transaction, the import as well, so no run
sees half of one. The page that saves a change shows it on the next
request.

The limit on requests is asked before a request opens its run, so it
reads the newest state, once a request. A number that a record keeps
when it is made stays with that record. A number that is compared
follows the new value for what exists as well:

| Setting | A change applies |
|---|---|
| `session_idle_hours`, `session_max_hours` | at the next request of each session: a shorter time ends older sessions, a longer one keeps a session near its end |
| `sessions_per_user` | at a user's next sign-in, which ends the oldest until the number fits. Nobody's session ends at once |
| `shown_once_minutes` | to what is shown after it. A secret kept to be shown keeps its time |
| `sign_in_failures` | at the next failure. The failures counted stay |
| `sign_in_lockout_minutes`, `sign_in_name_wait` | to what is locked after it. A lockout keeps its end. The failures counted leave after the new time |
| `rate_limit_per_minute`, `rate_limit_anonymous_per_minute` | at the next request. Each caller starts afresh under the new number, a caller refused under the old one with it. 0 switches the limit off |
| `discovery_per_minute` | at the next lookup |
| `link_seconds` | to the next link shared. A link shared before keeps its end |
| `thread_messages` | at the next thread read |
| `thread_references` | at the next message threaded |
| `changes_days`, `audit_days` | at the next purge: when the next record of its kind is written, an hour after the last purge at the earliest, and at the next start. A shorter time removes the older records then, which cannot be undone. A longer one keeps what is left. For `audit_days` 0 keeps every record from then on, `changes_days` is at least 1. A purge holds to the days it read when it started. `audit_days` holds for the sends and for the audit of administration |
| `outbox_retry_hours` | to the next job put in the outbox. A job waiting already keeps its end |
| `webhook_attempts`, `webhook_first_retry`, `webhook_longest_retry` | at the next failure of a post: the attempts are counted against the new number, the pause after it is the new one. A retry planned already keeps its time. `webhook_longest_retry` is not shorter than `webhook_first_retry`, and a change that would make it so is refused with the name of the other |
| `webhook_timeout` | to the next post. A post under way keeps its time |
| `attach_urls` | at the next `GET /v1/me`, so the MCP server takes it when it next asks for its caller |
| `providers` | at the next connection. A kind no longer named cannot be connected, the accounts of it connected before keep working. With none named, every kind can be connected. A name that is no kind of account is refused |
| `discovery_ispdb` | at the next lookup |
| `sync_interval` | at the next round: a round ends with the pause it began with. 0 switches the syncing off while the service runs, the watchers end and the worker looks again every 5 seconds, a number switches it on again. The status shows a worker switched off as before, as none |
| `sync_idle` | at the next round. Switched off, the watchers end within seconds, IMAP's with DONE within a step of its IDLE, and the accounts are polled. Switched on, the round starts the watchers |
| `imap_requests_per_minute`, `imap_burst` | at the next request to a server: a changed rate or burst starts a bucket of its own. An account's own limit wins |
| `imap_attempts`, `imap_first_pause`, `imap_longest_pause` | from the next failure. A server resting already keeps its end, and the failures counted stay. `imap_longest_pause` is not shorter than `imap_first_pause` |
| `connect_redirect_hosts`, `connect_loopback` | at the next sign-in of an app |
| `connect_second_factor`, `connect_resources` | at the next request of a connection |
| `log_level` | at once, see below |
| `oauth_microsoft_*`, `oauth_google_*` | at the next use of an account, which refreshes its token with the new app. A new secret for the same app ends nothing. After a new client id, another tenant or a removed app, the provider decides: an account it refuses has to be connected again. A sign-in started with the old app ends and asks to start again |

The level of the log is the one setting no run holds to its start. It
is the level of the process, so a change applies at once to every line
written after it, the service's own and those of uvicorn's loggers. A
change through the service sets it at once, one with `settings set`
beside the service when the service next looks at the store.

### What each entry of the register says

The register of the service names every setting once. Each entry of a
group says of its setting:

- `changeable`: it comes from the database once that is the source,
  and changes while the service runs.
- `confirm`: a change of it asks for the password once more and, where
  the user has one, the second factor, whichever way the change goes.
  A change of a setting without it asks in a dialog alone.
- `shown`: it is on the page, in the answer of `GET /v1/settings` and
  in `settings list`. Today every entry is shown.
- `step`: the settings of one step change together, held to the
  checks as a whole: the app of a provider.
- `adds`: the entries the configuration names always apply, and the
  stored ones come after them: the MCP instances.
- `at_start`: it is read at the start alone and shown, never
  changeable: the public address and the authorization server.

An entry that names none of them is confirmed, not changeable and
shown. Whether a setting is a secret follows from its type. Decided
2026-12-20: whether a change asks for the password is set per setting,
not by the way the change goes.

### On the page

Each group is a card that folds. Folded it shows its title, its
description, its count, and a tag with how many of its settings are
not at their default, none while all are. The page has one link to
the changes in the audit, in its head. The
page opens with every group folded, `?open=` names one to open, or
`all`, and after a save the page comes back with the group of the
settings open when they share one. A field searches the label, the help line, the name, the
variable and the value of each setting, and the title and the
description of each group, case ignored. It lists the settings that
match under their groups, opened. A match in a group's title or
description lists the whole group. A secret is never searched. The
search is the page's alone: `GET /v1/settings` answers every setting.

While the database is the source, every card holds a field for each
setting changed there, in one form for the whole page, saved at once
(2026-12-21): a tick for a yes or no, a field for a number, a choice
of a setting's values, a field per entry of a list with a field for a
new one, and **Reset to default**. An entry the configuration names
shows without a field and always applies. **Save** and **Discard** stand
at the head of the page, which stays in view, with the count of the
changes. A changed field is marked, a folded group counts its own.

Nothing is written before the Save. The Save asks the service what
would change: a value it refuses comes back in its field with its
rule, and nothing is saved. Otherwise a dialog lists each change, the
value now and after, and says what it ends, then asks for the password
and the second factor once for all of them. It confirms them as one
step: every change is written, or none, and the audit has a record of
each setting, `set` or `reset`. A wrong proof saves nothing and keeps
what was typed. A change is what the form holds against what the page
showed when it was made, so a field nobody touched writes nothing, and
a Save that changes nothing asks nothing.

What a change ends: a limit set to 0 is off. A shorter time to keep
records says the records it removes cannot come back. Removing the
last kind of account says that every kind can be connected then. A
shorter session time ends older sessions at their next request. A
second factor switched on refuses the users without one with their
connected apps from the next request. A removed MCP server has its
tokens refused from the next request. Each value carries a tag: the
default, from the configuration (the settings file and the
environment), or changed here.

Two steps stay steps of their own, each in a dialog with its proof:
**Take from the configuration** for one setting, and the app of each
provider of the card **Connecting accounts**: the client id, the secret
in a field that is never filled, empty to keep the one of the same
client id, and for Microsoft who may sign in. The dialog says how many
accounts of the provider, of every user, a new client id, another
tenant or a removal asks to connect again. A second button removes the
app, a third takes the one the settings file names. While the form
holds a change these steps wait until it is saved or discarded, and
leaving the page asks first.

While the configuration is the source the page offers the import
instead, with the same confirmation. Where the database holds other
values it names them, and replaces them only when asked to.

### On the host

| Command | What it does |
|---|---|
| `settings list` | the source, then each setting with its value, where it comes from, whether it changes while the service runs, and where the configuration names another value |
| `settings import [--overwrite]` | the database made the source, with the values the configuration names |
| `settings use-file` | the configuration made the source again, with the lines a settings file needs |
| `settings set NAME VALUE` | one changeable setting changed. `NAME` is the setting's name or its variable. A list is written as JSON. A secret is refused: it never comes as an argument. A client id is refused as well: it changes with its app |
| `settings unset NAME` | one changeable setting back to its default. For a client id it removes the whole app |
| `settings app microsoft\|google` | the app of a provider changed in one step: `--client-id`, `--tenant` for Microsoft, the secret from `--secret-file` or `--secret-asked`, `--without-secret`, or `--remove` |

These commands but `settings list` need a stored service. The host
needs no confirmation, and the audit names it as the actor.

The steps for an installation made before, in order:
[the service's README](../../../packages/mailbox-service/README.md#an-installation-made-before-the-settings-moved).

Changing a setting through the API is an idea, not a plan:
[IDEAS.md](../../IDEAS.md#changing-a-setting-through-the-api).
