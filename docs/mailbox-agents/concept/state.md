# Concept: state

Part of the [concept](../CONCEPT.md).

One database per agent, or per instance of one, on the storage of
`mailbox-common`, with numbered steps of its schema that are never
changed once released: a file of SQLite in `DATA_DIR` by default, or
with `STORAGE=postgres` a database of its own on a PostgreSQL server
(2026-11-27). The tables, the steps and what a reader may do are the
same on both.

**On a server.** Each agent and instance has a database of its own and
a role that owns it, and the state lies in the schema named after the
role. `storage provision` prints what an administrator runs once for
them, or runs it, and `storage move` copies a state file into an empty
database ([runtime](runtime.md#commands)), each counting key set past
the rows it copied. A writer makes the schema
where it is missing, brings it to the schema of its version and holds
an advisory lock, so a second writer is refused. At each start a role
that owns its database takes `CONNECT` and `TEMPORARY` from `PUBLIC`,
closing it to every other role of the server, and gives `CONNECT`,
`USAGE` of its schema and `SELECT` on its tables, those to come
included, to the roles `DATABASE_READERS` names. From a role it no
longer names it takes `CONNECT`, which shuts it out, and only where its
role owns the database. Name there only roles trusted as much as the
agent, such as the cockpit's: a reader can never change the state, but
any role that may connect to the database sees the key of the agent's
lock in `pg_locks` and can hold it, and then the agent does not start
([security](../../mailbox-service/concept/security.md)). A reader,
such as `status`, `health`, `report`
or the cockpit, reads at the schema of its version alone, without a
lock and without a step, on a connection whose transactions only read.
A server that is away is waited for as an upstream
([runtime](runtime.md)). `PROMPT_RETENTION_DAYS` must be `0`: the text
of a model call is never kept on a server (decided 2026-11-25).

| Table | Holds |
|---|---|
| `cursor` | the feed state token, and the ids of the accounts it was read for (revision 12, 2026-12-23) |
| `passes` | when the loop last showed progress, after a message, a pass or a slice of a wait, for the health check, and while it waits the code of the error it waits after and since when, for `status` and the cockpit: that of the gateway, such as `budget_spent`, of the mailbox service, of the database of the state or of a pass that fails. For accounts their ids stand behind the code, `account_unavailable: acc_1, acc_2` |
| `messages` | message id, account id, state, attempts, next attempt, and whether its effect was begun and not ended, set before the first action (2026-12-23), so the worker goes on to it without `admit`, also after a restart (revision 10, 2026-12-07) |
| `steps` | message, step, prompt version, model alias and the model reported, result, tokens, duration. A baseline's prompt version is the agent version, with `/` and the prompt version after it when the agent has one, such as `5/v4` |
| `actions` | message, action, its argument (the keyword, the path of the folder, or the form and the addresses of a forward drafted or sent), what was there before, when, stage, whether it was carried out, what it made (the id of the draft of a forward drafted, the job of the outbox of a forward sent), how a send ended: `sent`, `failed`, `unknown`, `cancelled` or `gone`, and why an action recorded only was held: `hold`, `sender_check` or `stage` (2026-12-06), empty for one carried out and for a row written before. A stage `keyword`, the former word of `suggest`, is written as `suggest` by migration 3 (2026-11-27) |
| `open_items` | for an agent that follows a message, `awaiting_reply`, with a deadline (`invoices` kept them without one until it was removed on 2026-11-25): message, thread, due, whether the keyword is on the message, the stage its keyword was recorded in without being set, closed and why, for `awaiting_reply` `replied`, `followed_up`, `keyword_removed`, `message_gone` or `discarded`. The keyword counts as on the message until the runtime saw it taken off, also after the item closed |
| `calls` | the full request and answer of a model call, only while `PROMPT_RETENTION_DAYS` keeps them |
| `examples` | for an agent that compares a new mail with earlier ones: a category the model chose for a message in a space of the agent, with the message, its thread, the embedding model and the length of the vector, the vector of the text the model read and when. One row per message and space. Added by revision 8 (2026-12-05) |
| `profile` | one row a command that opens the state to write sets when it starts, `worker`, `run`, `backfill` and `examples rebuild`, for a reader from outside such as the cockpit: the agent, its instance, the versions of the agent, the package and the prompt, the stage, the accounts, the keyword in effect, the poll and gateway seconds, the model alias and when it started. No secret, no text of a list and no address. Added by migration 4 (2026-11-27) |
| `meta` | the schema of the file, as the storage of `mailbox-common` keeps it for every database it opens. Added by step 5 of the old ones (2026-11-27) |

Beside them `alembic_version` holds the mark of the revisions.

The schema version is the row `schema_version` of `meta`, from schema
5 on. Up to schema 4 it was the file's `user_version`. A reader opens
the file read-only, takes no lock, runs no step, and refuses a file of
a schema newer or older than its own: the writer brings an older file
forward when the agent starts. A reader in a folder it
may not write, such as the volume of a stopped agent mounted read-only,
cannot open a file whose writer closed it cleanly in WAL mode: it opens
it once more as immutable, while no `-wal` lies beside it, and never
changes it.

**The old steps (decided 2026-11-18).** Up to schema 5 each step of the
schema is a class `VNNNN<Subject>` of `Migration` in its own module
`store/migrations/versions/vNNNN_<subject>.py`, listed at its number in
`MIGRATIONS`, which refuses a gap or a step out of place. A step holds
single SQL statements and, where it needs Python, the method `before`,
which answers notes. A writer runs the steps a file lacks when it opens
it, each in a transaction of its own with its `user_version`, and a file
newer than the program is refused. Before step 5 a copy of the file is
kept beside it. They are closed: no step is added there.

**The revisions (2026-11-27).** From schema 5 on the steps are revisions
of Alembic, run by the storage of `mailbox-common`, on a file as on a
server: a class `RNNNN<Subject>` of the base `Revision` in
`store/revisions/versions/rNNNN_<subject>.py`. The first, `r0005_baseline`,
makes a new database whole. A file the old steps brought to 5 is marked
as at it. `r0006_sends` (2026-12-03) adds to `actions` what an action
made and how a send ended, both empty for the rows before.
`r0007_waiting` (2026-12-04) adds to `passes` what the loop waits for
and since when, empty while it waits for nothing. `r0008_examples`
(2026-12-05) adds the table `examples`, empty. `r0009_held`
(2026-12-06) adds to `actions` why an action was held, empty for the
rows before. `r0010_cut_off` (2026-12-07) adds to `messages` whether
its effect was cut off. None of the rows before is. `r0011_counters`
(2026-12-20) sets the counting keys of `steps`, `actions`, `calls` and
`examples` on PostgreSQL past the rows they hold, for a state that
`storage move` copied before a move did so itself. It changes no
table, and on SQLite it has nothing to do. `r0012_cursor_accounts`
(2026-12-23) adds to `cursor` the accounts it was read for, empty for
the row before. The tables as
SQLAlchemy defines them are `store/schema.py`, held by a test to the
revisions and to the old steps with the revisions after them.

There is no way back. The store logs nothing: it keeps what opening did
as `Migrated`, and the command that opened the file logs it. A step that
shipped in a release is never changed, down to a comment: `RELEASED` in
`packages/mailbox-agents/tests/store/test_store_steps.py` holds the
sha256 of each released old step's module, and `RELEASED_REVISIONS`
there the sha256 of each released revision's module.

**A new table (2026-12-20).** The tables of today keep their shape. A
table made from now on follows these rules, and
`tests/store/test_store_schema.py` holds the first.

- Its key is NOT NULL. A counting key is `_counting_key` of
  `store/schema.py`, and the table says `**dialect.COUNTED`: a plain
  integer key of SQLite hands the number of a deleted newest row out
  again.
- A constraint has a name, the one PostgreSQL would give.
- A time is named as the others of the state are, a bare word such as
  `created`, `updated` or `at`. An index is `<table>_by_<what>`.

The tables of the state do not refer to each other. Nothing is deleted
from `messages` and `steps`, and from `actions` only an action that
was not done: one the mailbox service refused, a write whose answer was
lost and whose result is not there, and a hand-over not called because
the gateway or the service is away, the budget is spent or the setup is
wrong. So a purge of messages needs references
first. What the agents share with the service stands in its
[rules for a new table](../../mailbox-service/ARCHITECTURE.md#a-new-table).

What is stored: ids, decisions, evidence quotes, counts and times, and the
paths of folders and the keywords an action names or found. What is not: the text of a mail, its subject, its sender or an attachment. A message
is fetched again by its id when it is needed.

One exception, off by default: `MAILBOX_AGENTS_PROMPT_RETENTION_DAYS` above
zero keeps the full request and answer of each model call for that many
days, for finding an error. They are deleted after it, and the deleted
rows are overwritten in the file and in its write-ahead log.

A second exception: the `examples`. A vector is derived from the text of
a mail and is treated as that text: never in a log line, a span, a
metric or an error text. An example goes with its message, when the
message is found gone, and with the retention and the cap of examples
per space the settings of the agent set. Deleted, its row is overwritten
in the file and in its write-ahead log as a kept call is. On a server
it is kept as on a file, and no role of `DATABASE_READERS` may read the
table: each start takes `SELECT` on it back after it gave them every
table (2026-12-05). The text of a model call is still never kept there.

There is no session store. No step carries a conversation from one call to
the next. Context a decision needs, such as the thread, is fetched fresh.
