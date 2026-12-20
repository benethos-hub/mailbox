# Concept: the settings that apply

Part of the [concept](../CONCEPT.md): section 7.10.

## 7.10 The settings that apply

The service reads its settings once, at the start: from the
environment and from its settings file (7.4 names where that file is).
What applies then can be looked at, by someone with the right to it,
without a look at the host. Nothing can be changed this way. A value
changes in the environment or the settings file and with a restart.

### Where to see them

- `GET /v1/settings` answers the settings in groups, each with its
  value and where it comes from. `get_settings` in the Python client
  reads it in both clients.
- The page **Settings** of the UI shows them, a card per group
  ([UI 6.5](../ui/workflows.md#65-the-state-of-the-service-and-the-recovery-key)).
- `benethos-mailbox-service settings list` prints the same on the host,
  for the settings file that `--env-file` names or that the service
  would find.

### The groups

| Group | Title | What it holds |
|---|---|---|
| `limits` | Limits and sessions | the requests a minute, links to attachments, sessions of the UI, the lockout of the sign-in, autodiscovery a minute, the size of a thread |
| `retention` | Retention | how long changes and audit records are kept, how long the outbox tries |
| `connect` | Connected apps | the hosts a sign-in may go back to, the loopback, the second factor, the MCP servers whose tokens are taken |
| `running` | Sync and delivery | the sync worker, the retries of webhooks, the pace towards an IMAP server, the ISPDB, the kinds of account, the level of the log |
| `identities` | Sign-in with Microsoft and Google | the client ids, the secrets, the tenant |

Each setting names:

- `name` and `variable`: the setting and the variable of the
  environment that sets it.
- `label` and `help`: what it sets, in a few words and in a line.
- `type`: `integer`, `number`, `boolean`, `text`, `list` or `secret`.
- `value`: the value that applies.
- `set`: whether it has a value. For a secret, whether the secret or
  the file it is read from is given.
- `origin`: `default`, or `outside` when the environment or the
  settings file names it. The command line tells the two apart and
  names the path of the file.
- `minimum`, `exclusive_minimum`, `maximum` and `choices`, where the
  setting has them.

### What is never shown

- **A secret** says whether it is set. Its value and the path of its
  file are in no answer and no line.
- **The settings read at the start alone** are in no answer: what the
  process needs before it reads its database and what binds it to its
  machine. The address and the port, the public address and the
  proxies, the format of the log, the data folder, the storage and
  everything of the database server, the key provider and the master
  key, the hosts that may resolve to private addresses, the watchers
  of the sync worker, the metrics, the password hashes at once, and
  where the authorization server of connected apps is. The command
  line counts them.

### Who sees them

`get_settings`, in the group `settings.manage`, is a right of the
service. `admin` holds it. A caller that came through a connected app
is refused, whatever its user holds. Reading the settings is not in
the audit of administration.

The settings changed while the service runs are an idea, not a plan:
[IDEAS.md](../../IDEAS.md#settings-changed-while-the-service-runs).
