# Concept: runtime

Part of the [concept](../CONCEPT.md).

One loop per process. Each pass first asks the mailbox service for its
version: one of another version than the agents' ends the worker
([mailbox service](mailbox-service.md#the-version-of-the-service)). Then:

1. Read the feed from the stored cursor. On the first pass, start from the
   state of now. On `410` take a new state and run `backfill` over
   `BACKFILL_DAYS`. The backfill takes up new messages, and `skipped` ones
   anew, as the gap may have given one a keyword an actor waits for. Each
   open item is then observed as if it were updated: a change in the gap,
   such as a marked invoice moved into a folder, is not lost. An account
   that does not answer, or is not granted for the moment, holds up the
   backfill of its own mail alone (2026-12-22): the others are taken up,
   the feed is read on from the new state, and the account is asked again
   as any that is away. The cursor in the state file stays at the expired
   place until the last account caught up, so a restart in between runs
   the backfill of all once more and loses nothing. An account that cannot
   list a folder, such as POP3 the sent folder, has none to give and is
   left out. An account not granted for the moment needs the same without
   an expired feed (2026-12-23): the service leaves its changes out of the
   feed without a word, and the state moves past them. The same holds for
   one granted for other rights than reading: `GET /v1/me` still names it.
   So after each read the accounts granted are asked, those alone that
   name `list_all_changes`, and one that is missing, of `ACCOUNTS`
   or of those the cursor was read for, is owed its mail of
   `BACKFILL_DAYS`, logged as `feed.account_left_out`. An account that is
   gone for good holds the cursor in the state file until it is taken out
   of `ACCOUNTS`, or, where that is not set, until a start finds the
   cursor expired, as after a `410`.
2. For each event the agent routes to `decide`, record the message as
   `pending`. Hand each one routed to `observe` to the agent at once, and
   record it as `pending` when `decide_again` says so: an agent that
   waits for keywords is shown new mail and updates that way, so it keeps
   no row of a message it does not take (2026-12-04). One deleted since
   closes its open item as `message_gone`. A message whose fetch the
   service refuses is retried as a `pending` row, an observed one is
   logged and left.
3. For each `pending` message whose next attempt has come, at most 50 a
   pass, run the steps: fetch, `admit`, baseline, decision with its evidence
   check, effect. Each step
   writes its result before the next begins. For an agent that decides a
   message alone, `MODEL_CALLS_AT_ONCE` above 1 reads and decides that
   many of them at the same time, and then finishes them one after the
   other in the order of the queue (2026-12-05).
4. On the tick, ask the agent what is due and run the effects.
5. Store the cursor and the time of the pass, then sleep `POLL_SECONDS`.

What a pass does when something does not answer depends on what it is:

| What does not answer | What happens |
|---|---|
| The mailbox service as a whole | the pass ends, every message stays as it is, the cursor does not move, and the next pass waits twice as long as the last, up to `BACKOFF_CEILING_SECONDS` |
| The gateway | only the messages that ask a model wait, `pending` with no attempt counted. The rest of the pass runs, and the next one waits as above |
| One account | only its messages wait, with no attempt counted and however long it takes. The other accounts go on in the same pass (2026-12-22) |
| One message | it counts an attempt, or its update is left, and holds up nothing else |

**One message or its upstream (2026-12-22).** A gateway that times out on
one long mail looks like a gateway that is away, and a provider that
fails for one mail like an account that is. So the next message that
needs the same upstream is asked as well. Answered, the one before
failed for itself and counts an attempt. A second failure in a row says
that the upstream is away: it is not asked again in that pass, and no
message is to blame. A message that failed without such a verdict is
asked after the others in the next pass, so two of them in a row do not
pass for an outage. An account at which one message failed and no other
was asked is asked for the newest message of its inbox, as a quiet
account may have no other mail to tell the two apart by. Its folders
would not do: for POP3 the service names them without the server.

**An account** is away when its provider does not answer or refuses the
sign-in (`provider_*`), when its stored sign-in is missing or cannot be
read (`credential_missing`, `credential_unreadable`), or when it is not
granted to the agent's user any
more. The service answers `404` for such an account, as for a message
that is gone, so the accounts granted are asked before a `404` is
believed. The account is asked again after a wait that doubles as the one
after a gateway away. It is logged once, as `worker.account_away`, and
`status` names it. The tick leaves its items alone: a reply that still
waits there must close its item before a deadline marks it.

**Mail that waits holds up no other.** A pass takes up the messages
behind those that wait, however many wait, and a message that asked the
gateway in vain is not fetched again while it is away. The tick runs once
every message still due waits for the gateway or its account.

**A limit of the service on requests** (`429 rate_limited`) is waited out
within the pass, for the seconds the service names, up to five times a
request and 60 seconds each. A pass that ended at it would begin anew
with the same burst and never reach the end of a long feed.

**What a pass has read of the feed** is kept in memory until the cursor
moves, and what a backfill has looked at as well. A pass that ends early
is gone on with, not begun anew. After a restart the events since the
cursor are observed once more, which changes nothing.

A key whose budget is spent is waited for as a gateway away, and the
state notes what the loop waits for until a pass finds it answering.

A mail no text can be made of, its HTML being such that the reading of it
fails, is such a message (2026-12-23): it counts an attempt and is
`failed` after `MAX_ATTEMPTS`, and an update of it is left. The line
`messages.step_failed` names it as a `MessageUnreadableError`, with
nothing of the mail.

A mailbox service that answers its version but fails otherwise for one
message alone, with a `500`, would end every pass at that message. So the
worker counts the passes that end at the same message in a row, and at
`MAX_ATTEMPTS` of them the message counts an attempt, or its update is
left as a refused one is, with a line `messages.step_failed`, and the
pass goes on with the next (decided 2026-11-20). That holds for the feed,
for the backfill after an expired one and for the tick. A pass that ends
otherwise starts the count again. A service that cannot reach its
database answers `503` everywhere, `/v1/health` included, and is away as a
whole: the pass ends at the question for its version. A pass that fails with an error of
the agent's own, such as a key the gateway refuses, waits as after an
upstream away, logged as `worker.pass_failed` with its wait (decided
2026-11-20).

A worker that is told to stop ends its pass after the message it is at.
With `MODEL_CALLS_AT_ONCE` above 1 those are the messages under way, and
no other of the batch is begun (2026-12-23). What was decided of them is
stored. The cursor stays where it was, and the next start takes up the
rest.

An upstream away in the middle of a message's actions may leave some of
them taken: `filing` has moved the message out of the inbox, and setting
its keyword failed. When the worker runs that message again, it goes on to
its effect without asking `admit`, which would refuse it outside the
inbox, and the executor finds what is done there already (2026-11-20). The
worker keeps this mark in the state file, so it holds over a restart in
between (2026-12-07). It writes the mark before the first action and
takes it off after the last (2026-12-23), so a process that ends between
two actions, or a database of the state that goes away there, leaves it
as well.

The executor takes the actions of a message in order, records each with
what was there before and only then takes it, and counts what became of
it. What differs between the actions stands in a table, one record per
action (`runtime/kinds.py`): how it is checked and planned, what an
earlier pass left of it, whether it is taken through the mailbox service
or by the record itself, as a hand-over is, whether the rest of the
message waits on it, and whether the folders of the account are read
anew before it. A new action is a module of its own and one record there
(2026-12-04).

A state file that
cannot be read or written, one that is no SQLite file or a full disk,
or whose folder or lock cannot be made, ends the worker with a `StateFileError` and exit code 1: no pass goes on
without it (2026-11-19). A mailbox service of another version ends
it with a `ServiceVersionError` and exit code 2, as it ends `run` and
`backfill`.

A database of the state on a PostgreSQL server that is away is waited
for as an upstream: the call fails at once with a
`StateUnavailableError`, of the family `UnavailableError`, the pass ends
without deciding or changing anything more, and the loop waits as after
an upstream away, logged as `worker.upstream_away`. While it waits it
writes no progress, so the health check fails. The storage of
mailbox-common tries the server again after a pause of one second,
doubled after each failed attempt up to thirty, on a new session that
takes the lock of the writer again. A lock held by another session
counts as the server still away for a minute since it went, as the old
session of the worker may still hold it until the server ends it
(2026-11-28). When another agent still holds that lock after the
minute, the worker ends with a `StateFileError`, as for a state file
that fails (2026-11-27).

Message states: `pending`, `skipped` (not admitted, or gone from the
mailbox, also when it went in the middle of its actions), `decided` (recorded and not acted on, such as a label whose quote
was not found), `done` (its effect carried out, in whatever stage),
`failed` (given up after `MAX_ATTEMPTS`, or more model calls asked for
than the limit per message allows).

The steps of one message: fetch, `admit`, baseline, decision, effect.
They run in two parts. Reading and deciding (fetch, `admit`, baseline,
decision) changes no state of the message and answers what it met.
Finishing sets the state for that, or carries out the effect. One at a
time the two parts follow each other directly. With several at once the
first part of up to `MODEL_CALLS_AT_ONCE` messages runs at the same
time, and the second part of each at its turn in the queue, so an upstream
away is met at the same message as one at a time. The first gateway away
among them fails every later model call of the pass at once, without a
request. After a mailbox service away no further message is started. A
decision made for a message the pass did not reach is stored, and the
next pass takes it as it is, with no new call. The
message is fetched anew before the effect when the decision asked the
model, so the agent acts on where it lies now: another agent or a person
may move it while the model answers, and one deleted meanwhile is
skipped. The baseline is stored once per agent version and prompt
version, so `report` never shows a baseline older than the decision
beside it (since 2026-11-18). The decision, with the model
calls it made and its evidence checked, is stored once per prompt version
and model alias. When the agent has made its model calls of the day, a
message that asks one waits for the next day.

An agent may compare a mail with its earlier decisions while it decides,
through `alike` of its context ([agent contract](agent-contract.md),
2026-12-05). The text it asks for is embedded once per attempt by the
model `EMBEDDING_MODEL` names, at most `embeddings_per_day` of its limits
a day, and recorded as a step `embedding` with the model, the tokens and
the duration, never the vector or the text. The vector is cut to its
first 512 numbers and made of length 1 anew, and is compared with the
examples of the space under the same model and length only, so a changed
model starts with none. The examples are read from the state once per
space and kept in memory. After the decision is stored, a decision of
the model the check did not refuse leaves its examples, as the agent's
`exemplars` name them, each with the vector of this attempt. A message
found gone loses them. Each pass of the worker deletes the examples older
than `ALIKE_RETENTION_DAYS` and keeps the newest `ALIKE_EXAMPLES` per
space. A text the embedding service refuses gives no neighbours, and the
mail goes to the model. An embedding service away is the gateway away.

Rules:

- **Idempotent steps.** A step whose result is stored for the same message,
  prompt version and model is not run again. A repeated feed entry is
  harmless.
- **The cursor moves last.** A crash repeats work, it does not skip mail.
- **One writer.** A process is the only writer of its state file. It holds
  an exclusive lock on `<agent>.db.lock` beside it while the file is open,
  so `run` or `backfill` beside a running `worker` is refused. Readers
  such as `status` and `report` stay free (decided 2026-11-17).
- **The profile at the start.** `worker`, `run`, `backfill` and
  `examples rebuild` write the profile of the agent into its state file
  when they open it: the stage,
  the accounts, the keyword, the poll and gateway seconds, the model
  alias and the versions ([state](state.md)). A reader from outside, such
  as the cockpit, holds none of these settings. `eval` and the live
  checks write none.
- **A new prompt or model does not rewrite history.** `backfill` runs old
  messages again under the new version and keeps both results.
- **At once only the decisions.** Several messages are decided at the
  same time only for an agent that says it decides a message alone
  (`decides_alone`, [agent contract](agent-contract.md)), and only up to
  `MODEL_CALLS_AT_ONCE`. Everything that changes a mailbox stays one at
  a time and in the order of the queue. The daily limit of model calls
  counts the calls under way as well (2026-12-05). A message decided at
  once with others does not see the examples their decisions keep, so
  with `alike` a result may differ from one decided alone.

Measured on 2026-12-05 on the 26 invented mails of the live setup's test
account, `categorization` in `shadow` with one dimension of four topics
and no sender rule, the hosted alias, a backfill into a new state each
time, the account at the service's default pace of 60 requests a minute:

| At once | Seconds | Mails a second | Steps `model` | Gateway or service away |
|---|---|---|---|---|
| 1 | 56.9 | 0.46 | 23 | 0 |
| 2 | 60.0 | 0.43 | 23 | 0 |
| 4 | 63.6 | 0.41 | 23 | 0 |
| 8 | 62.7 | 0.41 | 23 | 0 |

The seconds count from the backfill to the last message. At this pace the
account is the wait, not the model: about one request a second reaches the
mail server, and one at a time the answers of the model fill the pauses
the pace makes anyway.

Measured again on 2026-12-06 with service 0.14.0 on the same mails, 23
of them reaching the model, `categorization` in `shadow`, a new state
each time, and the test account's pace raised to 600 requests a minute.
No run had a failure. The hosted alias `mail-classifier`:

| At once | Seconds | Mails a second | Seconds of the model, summed | Requests to the service |
|---|---|---|---|---|
| 1 | 41.4 | 0.63 | 40.3 | 71 |
| 2 | 21.2 | 1.23 | 35.5 | 76 |
| 4 | 13.2 | 1.97 | 38.9 | 63 |
| 8 | 9.0 | 2.88 | 42.6 | 70 |

Eight at once are about 4.6 times as fast, and no request was answered
`429`. A mail takes about 2.7 requests to the service. So the next pace to
meet is the service's limit per token, 120 requests a minute with a
burst of 60.

The local alias `mail-classifier-gpu` on one graphics card, by the slots
of its model server. The context of 16384 tokens is split among the
slots:

| Slots | Context per slot | At once | Seconds | Mails a second | Seconds of the model, summed |
|---|---|---|---|---|---|
| 1 | 16384 | 1 | 12.6 | 2.06 | 11.6 |
| 1 | 16384 | 2 | 13.7 | 1.89 | 21.0 |
| 1 | 16384 | 4 | 13.6 | 1.91 | 40.2 |
| 2 | 8192 | 1 | 12.5 | 2.08 | 11.5 |
| 2 | 8192 | 2 | 10.3 | 2.52 | 14.8 |
| 2 | 8192 | 4 | 10.1 | 2.57 | 27.3 |
| 4 | 4096 | 1 | 12.2 | 2.13 | 11.2 |
| 4 | 4096 | 2 | 10.8 | 2.42 | 15.4 |
| 4 | 4096 | 4 | 9.0 | 2.90 | 23.4 |

Four slots and four at once are about 1.4 times as fast. With one slot,
more at once only wait in its queue. The card's memory hardly moves with
the slots, a peak of 8192, 8295 and 8380 MiB of 12282. The local model
answers a mail in under a second, so reading the mail takes most of the
time. No prompt was cut: the largest, with its answer, had 478 tokens.

So several at once pays only where the account's pace lets more requests
through than the default of 60 a minute, and most where the model is
slow. 26 mails are a small sample.

Rollout stage, per agent, in `MAILBOX_AGENTS_STAGE`:

| Stage | What the agent does |
|---|---|
| `shadow` | records what it would do, changes nothing |
| `suggest` | sets its keyword, drafts a forward, moves and sends nothing |
| `full` | every action it declares, a forward sent among them (2026-12-03) |

The middle stage is called `suggest` (decided 2026-11-27): in it an
agent leaves something the owner sees and takes back in one step, and
moves or sends nothing. Its word before was `keyword`. A state file is
migrated to the new word ([state](state.md)), and a setting or a list
that still says `keyword` is refused since 2026-12-04.

A new agent starts in `shadow`, the stage while none is set. One whose
prompt or model changed belongs there again until the evaluation was run
again. The stage is a setting, and no start changes it: the owner sets it
back. The first command that opens the state in `suggest` or `full` with
another prompt version or model than before writes the warning
`process.decides_anew`, and goes on (2026-12-22): `worker`, `run`,
`backfill` or `examples rebuild`. Whoever runs `backfill` after such a
change reads it there, and the worker started after it says nothing more.
A changed list changes the prompt version as well, that of
`categorization` and that of an actor such as `filing`, which asks no
model.

## Commands

| Command | What it does |
|---|---|
| `worker --agent <name>` | runs one agent pass after pass until SIGTERM or SIGINT |
| `run --agent <name>` | one pass, then the counts per state |
| `backfill --agent <name> [--days N]` | takes the messages of the last days up anew and runs them: those of the inbox and of sent mail, and those of the folders the agent wants besides, such as the folders an instance of `categorization` with `"on": {"arrival": "folders"}` takes up. A message the agent only observes when it arrives is taken up when it carries a keyword the agent waits for already, as an update would take it up. It runs until no message is due, and stops with exit code 1 after the first round that found the gateway away. A mail that cannot be read while its account answers is left, with a line `messages.step_failed`. The command says at its end how many it left, with exit code 1 |
| `report --agent <name> [--limit N] [--state S] [--offline]` | [report](#report) |
| `eval --agent <name> --gold <file> [--recognizer R] [--reports DIR]` | [evaluation](evaluation.md), with `--recognizer` one part of the agent scored alone |
| `check AGENT[/INSTANCE]=FILE...` | reads several agents together, each with the settings file it runs with, and names each circle of agents that set each other off, exit code 1 when there is one, else 0. A keyword one waits for that none of them sets is a note ([chains of agents](chains.md)) |
| `health --agent <name>` | exit 0 while the loop makes progress, [operation](operation.md) |
| `status` | the version of the mailbox service and whether it matches the agents', or why it was not asked, such as a refused token, then for each agent whether it is ready, which setting it misses, whether it may send and hand attachments on and whether a sender check is missing, in each account `ACCOUNTS` names or else in each account the user is granted, where its state lies, its counts and its last progress, and while its loop waits for what and since when: the gateway, a key whose budget is spent, the mailbox service, the database of its state, or an account by its id. With `STORAGE=postgres` it reads the database once, says where it lies first, and shows the counts under the agent whose profile it holds |
| `cockpit` | the read-only pages of what every agent did, until SIGINT or SIGTERM, only with its secret ([cockpit](cockpit.md)) |
| `paths` | the settings file, the data folder and each state file, and a state file at the place before ([configuration](configuration.md#where-the-settings-and-the-state-files-are)). With `STORAGE=postgres` the database of the state in place of the files: its name, host, port and schema, never a password |
| `storage provision --agent <name> [--apply --admin-url URL --admin-password-file FILE]` | prints what an administrator of the PostgreSQL server runs once for the database of the agent and instance: a role that signs in, without its password, a database it owns, closed to every other role, and once per server the role `agents_read`, without sign-in, with the role `agents_cockpit` as its member. Role and database are those of `DATABASE_URL`, or else `agent_<agent>` and `agent_<agent>_<instance>`, the dashes of the instance as underscores (2026-11-27). A name longer than the 63 characters of PostgreSQL is refused, never shortened. With `--apply` it runs that itself, as the administrator the two options name for this call alone, and sets the password the file `DATABASE_PASSWORD_FILE` holds: the agent then starts on it. A role or a database of the names that exists already stops it |
| `storage move --agent <name> [--check]` | copies the state file of the agent and instance into the database `DATABASE_URL` names, in the schema of its role, made where it is missing, and compares every table on both sides by its rows and their sum. The database must hold no table yet, and neither side may be in use by a running agent: stop it first. The file stays as it was. `STORAGE=postgres` then starts the agent on the database. With `--check` it only holds every value of the file to its column, writes nothing and needs no server |
| `examples rebuild --agent <name>` | embeds the examples of the agent anew under the embedding model `EMBEDDING_MODEL` names now, with their categories and no chat call, as after a change of the embedding model (2026-12-05). For each example of a space the agent still has whose model is not the one in use, it fetches the message, embeds the text the agent embeds for that space, and keeps the category, the thread and the first time, so the retention counts from the decision. The model in use is the one the first embedding reports. A message gone loses its examples, a message the mailbox service refuses to read and a text the embedding service refuses are skipped and left to the retention, an example of a space the agent has no more is left to the retention. The calls are steps `embedding` and count against `embeddings_per_day`: past it the rest is left, and a run again goes on where it stopped. An embedding service away ends it with exit code 1, a mailbox service of another version refuses it with exit code 2 before a message is read. It writes the state, so it is refused beside a running agent. It prints counts alone: rebuilt, gone, skipped, left |

`--env-file` names the settings file for every command. An error to
correct ends with exit code 2, a mailbox service of another version
among them, an upstream that is away or an unreadable state file with 1. `status` and `paths` start no agent and change
nothing. `status` names a state file it cannot read, or one of a newer
schema, and goes on with the next agent. `health` answers 1 for both.

## Report

`benethos-mailbox-agents report --agent <name>` shows what an agent decided
and did, or in `shadow` would have done: per message the subject and sender,
the decision, the evidence and the action (decided 2026-11-17). The state
file holds ids only, so subject and sender are fetched from the mailbox
service at the moment of the report and are never stored. Without it the
stage `shadow` could not be reviewed.

The report lists the newest messages first, 50 unless `--limit` says
otherwise, and with `--state` those in one state. Per message it prints
sender and subject, the decision with its source, model, fields and
details, each quote and whether it was found, the label of the baseline,
and each action with its stage and whether it was carried out or would
have been. It ends with what the agent has to say about the messages shown. For `categorization`, per
dimension and category what became of its mail
([the chain](categorization-chain.md#7-report)), the senders in
no group that wrote most often, and the senders two groups name alike.
These counts cover the messages shown. When the state file holds more,
in `--state` if named, a line before them says how many of how many they
count and which `--limit` counts all (2026-11-22). It opens the state file
read-only, or with `STORAGE=postgres` the database of the state, so it
runs beside the agent. Without a state there it stops with exit code 2.
`--offline` reads the state alone, without subject and sender. What
it prints goes to stdout for the person who asked and never to the log.
