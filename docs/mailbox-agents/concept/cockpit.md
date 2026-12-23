# Concept: cockpit

Part of the [concept](../CONCEPT.md).

> **Experimental:** it may change a lot or go away. [What that means](../../EXPERIMENTAL.md).

**Status: prototype, 2026-11-27.** The cockpit is a small tool beside the agents, not a part of them to
rely on: it may change or go away in any release (2026-11-30).

Its stylesheet,
`cockpit/static/css/app.css`, is a copy of the one of the mailbox
service, `web/pages/static/css/app.css` of `mailbox-service`, held equal
byte for byte by `tests/test_cockpit_parity.py`: a wheel carries the files of
its own folder alone.

The cockpit is a page of what every agent did, for its owner. It reads
the state files and shows each instance: its profile, its state, its
counts, its decisions, its open items, the newest results, and one
message with its decision, its evidence, its steps and its actions. A
forward sent shows how it stands beside whether it was carried out:
waiting, sent, failed, unclear, cancelled or gone (2026-12-03), and so
does `report`. Its tag takes its colour from that end: green for sent,
red for failed and cancelled, amber for one that waits, is unclear, is
gone or ends in a word the cockpit does not know. Every other action
carried out is green, one recorded only has no colour. The overview
colours the ends under what failed by the same table. Where a row of the newest results has fields, such as the
card of `summarizing`, the page of the instance shows a column of them,
`name: value` in the order the state keeps them, the first 120
characters, escaped as every text of a mail (2026-12-03). It is the
same for every agent and knows the field names of none.

The results of an instance narrow and page (2026-12-12). A form with
method GET above the table chooses:
- the state,
- a keyword the agent recorded for the message, carried out or not,
  each with its number of messages,
- in the same field "without a keyword": a message decided or done with
  none recorded, `keyword=-` in the address, with its number as well,
- the label of its newest decision, each with its number,
- who made that decision, the rules or the model.
The choices hold together. The header names how many messages match.
"Older" leads to the next rows from the position of the last one, and
keeps the filters and the limit. "Newest" leads back to the first page.
Both stand above and below the table, with how many of the matches the
page shows (2026-12-12). The position is one value in the address. Every
value of the address is checked before it is used, and one that does
not fit, such as a keyword the state does not hold, answers `400`.
There is no filter by time, since `created` is when the agent took a
message up. The command `report` keeps its state alone.

The page of an instance is built around that list (2026-12-12). The
form, "Older", "Newest" and "Clear filters" lead to the list itself,
below the profile and the counts, so a step does not start at the top
of the page. "Clear filters" stands only while a filter is set. A field
of the form without a choice is left out, a keyword where the instance
recorded none, a label and who decided where it has no decision, unless
the address chooses a value in it, so no filter works unseen. The profile is folded to one line with the agent, the stage and
the state. A notice stays open. Each count of the messages' states is
a link to the list narrowed to that state. The decisions of the last
24 hours stay plain, as their number counts only one day and the
filter by label does not. A row of the list is two lines: the day and
the clock, the message, the decision with who made it, its state where
that is not `done` and the label of the rules alone where that differs,
the fields where there are any, and the actions. The pages say who
decided as "the rules" or "the model", and the label the rules gave
beside a decision of the model as "The rules alone". An action carried
out reads as the overview counts it, such as "Keyword set", one recorded
only as a plan with the reason it was held, such as "Set keyword ...,
not carried out, by the stage". An open item links its message. An id
longer than 20 characters that is the text of a link or a line is
shortened to its first 8 and last 6 characters, the whole of it in the
element's title.

The page of a message names it by its subject, or its id without one
(2026-12-12). Its card "Message" shows the sender, the subject, when it
was taken up and its state first, the two ids last and whole. The card
"Decision" holds the facts of the decision, a row only where it has a
value, the fields and details, and the evidence. Steps and actions are
cards of their own. A row of the list links its message with the filters
of the list, and the page of the message shows "Newer" and "Older"
within that list, the whole list without a filter. Its crumb leads back
to the page of the list that starts with the message. A message that no
longer matches its filters has the neighbours of its place. Each page of
a message reads two rows more for them, one in each direction.

The page of a message links to the mail in the mailbox service when
`COCKPIT_SERVICE_UI_URL` names the service as the owner's browser
reaches it (2026-12-12). The link leads to the service's own page of
the mail, with both ids as parts of the address. It is there also
without a token of the service, since the owner signs in at the service
with their own account. Without the setting there is no link, as
`SERVICE_URL` is the address the agents reach the API at, which the
browser may not reach. What the link cannot promise: the owner must be
signed in at the service and allowed to read the account, and a mail
moved or deleted since is answered by the service's own page.

A page of each day shows every instance with what it did that day
(2026-12-03): how many messages it took up, decided and failed, and its
actions by how they ended, a send and a hand-over as the other pages say
it. Where an instance's agent declares which of its labels want the
owner (`wants_owner`, [agent contract](agent-contract.md), 2026-12-06),
such as `summarizing`, the decisions it made that day stand below as
cards, the newest 50, each with its label and fields and, when the
mailbox service answers, the subject and the sender. A message decided
again, as after a change of its prompt, is one card with what it was
decided last, here and on the overview. A day is a day in
the time zone of `MAILBOX_AGENTS_COCKPIT_TIME_ZONE`, from its midnight to
the next, so a day of a clock change has 23 or 25 hours (2026-12-06).
Unset, it is a day in UTC. The states keep their times in UTC, and the
pages show them in the zone. The model calls since midnight stay in UTC,
as the runtime counts its daily limit there. A day is
`/days/YYYY-MM-DD`, and `/days` leads to today. It links the day
before and the day after, none after today, as "Earlier day" and "Later
day", and "Today" while it is not today's (2026-12-12). It is a page alone and
reaches no one by itself.

The first page, `/`, is an overview for the owner (2026-12-06). It
covers the last seven days in the cockpit's time zone, from midnight six
days before today until now, and names that span at its top. In this
order:

1. **Needs you.** The cards of every instance whose label its agent
   declares in `wants_owner`, each with its fields, the instance, a link
   to the message and, when the mailbox service answers, the subject and
   the sender. The cards whose `due_field` reads as a day come first,
   the nearest first, and a day before today is marked overdue. Then
   those whose field holds a text that reads as no day, then those
   without one, both the newest first. The field is always shown as the
   state holds it, so a text read wrongly only changes the order. What
   reads as a day is narrow on purpose: `YYYY-MM-DD`, also at the start
   of a date with a time, `D.M.YYYY`, and `D.M.` with the year of the
   decision, the next year when that day lies more than 30 days before
   the decision or that year does not have it, as 29 February. A name
   of a month or a weekday is not read. An agent whose loop waits for
   something that does not answer, such as an account, stands here with
   what it waits for and since when, and counts among what needs the owner
   (2026-12-22), as on the page of the agents and on its own. Below the
   cards stand the messages with an action held because the sender
   check did not pass, of every instance, the newest twenty of each,
   the newest first, leaving out one carried out later. A row says
   first that the check did not pass, then the sender and the subject,
   as they may be forged, then what waits: the keyword, or the action
   alone for a forward or a hand-over, and the instance. The page of a
   message names, beside an action recorded only, why it was held: by
   its group, by the sender check or by the stage. Then stands what
   failed: per instance how many messages ended `failed`, as one link to
   the list of the instance narrowed to `failed`, which holds every failed
   message, the newest first, the sends and hand-overs that ended failed,
   unclear or refused, and every instance that cannot be read
   (2026-12-12). An instance that is only stopped is no entry there, as
   stopped means that no writer holds its state file, after a stop on
   purpose as after a crash. While one is, the sentence that nothing
   needs the owner says how many agents are stopped and links them.
2. **Done.** What was carried out, counted by what it means and not by
   instance: a keyword set, a folder moved to, by its name, and a
   forward or a hand-over by itself alone. A forward counts once it was
   sent, not when it was given to the outbox. An address is never shown
   there. Each row links the instances that did it.
3. **For your information.** The other cards of those agents, folded,
   the newest first.
4. **The agents.** One line: how many run, how many are stopped or
   cannot be read, linking the table of the instances at `/agents`.

It reads at most the newest 200 decisions of an instance that want the
owner, and apart from them the newest 200 of all its decisions, so a
day of many cards for the owner's information never pushes out what
needs the owner. It shows at most 100 cards and says so when it cut,
and a page that cut never says that nothing needs the owner. Every
page behind the sign-in names Overview,
Days and Agents at its top, and an error page leads back to the overview. Like the page of a day, the overview only
reads, asks no model, and reaches no one by itself. Nothing on it can be
ticked off.

It only reads. It writes no state file, changes no mail, asks no model
and holds no token of an agent. It reads a state file through the
methods of the store alone, opened read-only for one request.

It finds the instances through sources behind one seam of the store,
`store/instances.py`, which the runtime reads the results of other
agents through as well: a source names its instances, and each opens its
state for reading and says whether its writer stopped. The pages do not know which source an instance comes
from. A name a source before took already is not shown a second time.

Decided on 2026-11-27:

- It stands apart from the pages of the mailbox service, a command of
  the agents of its own.
- It is built with the framework of the service: FastAPI, Jinja2 and
  `python-multipart`, served by uvicorn.
- It is started by hand, never by itself: `benethos-mailbox-agents
  cockpit`. It serves until SIGINT or SIGTERM.
- As a prototype, a person signs in with one secret, read from a file.

## Where it reads from

Every `*.db` in `DATA_DIR` and in its direct folders, so a folder per
volume of an agent needs no setting of its own. An instance is named by
its file without the ending. A later file of a name already taken has
the name of its folder before it, and a number after it while that name
is taken too, such as `x-a-2`. A page names an instance and
never takes a path from its address: a name it does not find is a page
of 404.

The worker writes its profile into the state file when it starts, as
`run`, `backfill` and `examples rebuild` do
([state](state.md)): the stage, the accounts, the keyword, the seconds
between polls and of a model call, the model alias and the versions. The
cockpit holds none of these settings and reads them there. A file older
than the profile, or one whose worker has not started since the update,
shows its name and counts and says "no profile yet".

A file that cannot be read, is no state file, or is of a newer schema, is
a row with its reason, never an error of the page. So is a state that
fails while its page reads it. An error no page expects is a page of
its own with the headers below, and a line in the log names its class
alone.

### On a PostgreSQL server

With `COCKPIT_DATABASE_URLS` the cockpit reads the servers it names as
well, signed in with a role of its own, such as `agents_cockpit`, a
member of the read role `agents_read` that `storage provision` makes
(2026-11-27). On each server it finds every database the role may
connect to, and in it each schema where it may read the table
`profile`: that is an instance. The cockpit shows what its role may
read. An owner gives it that by naming the read role in
`DATABASE_READERS`, which the agent grants at each start, and any role
that owns such a table could give it as well. A table that only
`PUBLIC` may read is left out. A database whose owner did not, or the database of the service,
which it closes to every other role, is not found. The instance is
named by its database, with its schema after it where the database
holds several.

It reads on a short connection of its own for each instance and
request, whose transactions only read, without a lock and without a step
of the schema. A database that answers with another schema, or a server
that is away, is a row with its reason. No file says whether a writer
there stopped: an instance without fresh progress is `silent`.

Every role of a server sees the names of all its databases. The read
role sees no row of a database it was not given. It can never change a
state, but in a database it may connect to it sees the key of the
agent's lock in `pg_locks` and could hold it, so that the agent does
not start: give the read role only to the cockpit and to roles trusted
as much as the agent.

## The state of an instance

| State | When |
|---|---|
| `healthy` | a writer holds the file and its last progress is within the window of its health, worked out from the numbers of its profile |
| `silent` | a writer holds the file and its last progress is older |
| `stopped` | no writer holds the file. Never on a server |
| `no profile yet` | a writer holds the file, which has no profile |
| `unreadable` | the file cannot be read, with the reason |

A writer in WAL mode keeps `-wal` beside the file with what it wrote, at
the least its profile, and takes it away when it closes the file
cleanly. A reader in a folder it may write leaves an empty `-wal` behind,
which says nothing of a writer. So the file of a writer that was killed,
or that stopped while the cockpit read it, reads as running, and as
`silent` once its window has passed. A reader from a folder it may not
write, such as a volume mounted read-only, opens a cleanly closed file as
immutable ([state](state.md)).

**Measured on 2026-11-27** with the image of the agents built from the
repository, a writer and the cockpit in two containers, the volume
mounted read-only in the cockpit. A writer that runs shows as `healthy`.
After `docker stop` it shows as `stopped` and is still read. After
`docker kill` it shows as running until its window has passed. When the
cockpit starts first, Docker makes the volume owned by root, and the
agent that mounts it at `/data` later still writes to it: Docker gives
the empty volume the owner of `/data` in the image, uid 10001.

## Signing in

`COCKPIT_SECRET` or `COCKPIT_SECRET_FILE` holds the secret. Without it
the cockpit does not start. Whoever holds the secret sees everything the
state files hold, the quotes of mail among it.

- The secret is compared in constant time. The form of the sign-in
  carries a nonce that a cookie holds, so a page of elsewhere cannot sign
  a browser in.
- A session lives in the memory of the process, for 8 hours without a
  request and 24 hours at most. A restart signs everyone out. Its cookie
  is `HttpOnly`, `SameSite=strict` and ends with the browser. It is
  never `Secure`: the cockpit serves plain http and believes no
  forwarded header. It is meant for `127.0.0.1`, its default, or a
  tunnel.
- Ten failed sign-ins from one address in 15 minutes hold it for 15
  minutes. The page names only the wait. The address is that of the
  connection: no `X-Forwarded-For` is believed.
- Signing out is a form with a token of the session.
- A page says nothing it takes from its address: a notice is chosen by a
  key from a fixed list.

The numbers are those of the pages of the mailbox service.

## Subject and sender

The state file holds ids. The cockpit fetches subject and sender from the
mailbox service when `SERVICE_URL` and `SERVICE_TOKEN` or
`SERVICE_TOKEN_FILE` are set, and shows the ids alone otherwise. Its
token is best one of a user of its own with `mail.read` alone. Its line
in the log says when it shows the ids alone. A mailbox service that
does not answer, or whose settings are wrong, leaves the ids alone as
well, and the page says so.

A page of an instance asks for the subjects and senders of all its rows
in one request per account and per 100 rows (`get_message_summaries`),
a message page for its one message, neither for the folders of the
account. The command `report` reads the same way. An account the
service refuses shows its rows without subject and sender, the rows of
the other accounts keep theirs. An account whose provider does not
answer shows its rows with the ids alone as well, and the page says
that an account did not answer. A refused token ends the asking for
the page.

The cockpit keeps one client of the service while it serves, opened
with the first page that needs it. A token the service refuses drops
that client, so the next page reads the settings anew, the token file
among them. The service paces
the requests to an IMAP server, 60 a minute by default
(`MAILBOX_SERVICE_IMAP_REQUESTS_PER_MINUTE`): measured 2026-11-30 on the
live setup, a message page took about two seconds while it read the
folders as well, and about one without them. The page of an instance
with 26 rows took 16.6 s and 27.8 s with one request per row, and 0.3 s
and 0.1 s with one request for all (measured the same day).

## Every answer

- `content-security-policy: default-src 'self'; script-src 'none';
  style-src 'self'; img-src 'self' data:; frame-ancestors 'none';
  form-action 'self'; base-uri 'none'`
- `x-content-type-options: nosniff`, `referrer-policy: same-origin`
- `cache-control: no-store` for a page, `no-cache` for the stylesheet.

No page holds a script or a style of its own or loads anything from
elsewhere. Everything from a state file or a mail is foreign text: it
passes `text_values.escaped` of `mailbox-common`, and the page escapes it
as HTML, and no template marks a text as safe.

## Its limits

- One machine for the files: it reads the state files it can reach on
  its disk or its volumes, and the servers `COCKPIT_DATABASE_URLS` names.
- Paging by position, 50 rows by default, 200 at most, and filters by
  state, keyword, label and who decided. No search by subject or
  sender, since the state keeps neither. A day leads one day back and
  one day forth.
- Nothing to change: no stage, no list, no pause.
