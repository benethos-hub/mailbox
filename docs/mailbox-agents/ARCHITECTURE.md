# Architecture of Mailbox Agents

```
                 mail servers
                      ^
                      |
        +----------------------------+
        | mailbox service            |   accounts, change feed,
        | (packages/mailbox-service) |   one user per agent, audit
        +-------------^--------------+
                      | REST, benethos-mailbox-client
        +-------------+--------------+
        | mailbox-agents             |   one image,
        |   categorization  + state  |   one process per agent,
        |   awaiting_reply  + state  |   one state per agent: a file
        |   inquiries       + state  |   of SQLite, or a database of
        |   summarizing     + state  |   its own on PostgreSQL
        |   counting        + state  |
        |   filing          + state  |
        |   forwarding      + state  |
        |   handover        + state  |
        +-------------+--------------+
                      | OpenAI-compatible HTTP, one key per agent,
                      | and A2A for handover
        +-------------v--------------+
        | model gateway              |   aliases, allowlist and
        | (not part of this project) |   budget per key
        +-------------+--------------+
                      |
            model backends, local or hosted, and other agents
```

How one message passes through one agent:

```
trigger          selection        decision                  effect
---------------------------------------------------------------------------
change feed  ->  code: is    ->   1. baseline (rules)   ->  shadow
tick (clock)     this mine?       2. model, one call,       suggest
                                     schema, no tools       full
                                  3. check in code:
                                     schema, evidence

             every step is recorded in the agent's state file
```

## Layers

Each layer imports only the layers below it.
`packages/mailbox-agents/tests/test_layers.py` holds the order, a row per
top-level module.

- `errors`, `records` and `logbook` import nothing of the package.
  `settings` stands on `errors`.
- `contract` and `store` stand on these. `sources` and `llm`, the two
  upstreams, stand on `errors` and `records` alone. `telemetry`, the
  spans, stands on `errors`, `logbook` and `settings`.
- `runtime` holds everything below it but `sources`, `telemetry` among
  it.
- `agents` see `contract`, `records`, `settings` and `errors`, never
  `sources`, `llm`, `store` or `runtime`.
- `evaluation` stands on `runtime` and `store`.
- `serving`, an application on a port of its own, stands on `errors`.
- `peers`, the entrance for peers over A2A, stands on `records`,
  `settings` and `serving`: it is handed what classifies a message.
- `cockpit`, the pages of what every agent did, stands on `contract`,
  `store` and the layers below them, and on `runtime` and `serving`:
  it reads the states through the store, and the command line hands it
  the reader of the mailbox service.
- `cli` wires everything on top, and `__main__` calls it.

Of the other packages of the repository, the agents take the client,
in `sources/mailbox/` alone, and `mailbox-common` with its extras
`paths`, `settings`, `storage` and `times`: the lines of the log, the
masking of secrets, the digest of a secret, text, pauses, the plain
text and the addresses of a mail, settings from a file, the folders of
the operating system for settings and state files, as the service and
the MCP server have them, the storage of the state, its lock among it,
on SQLite and on PostgreSQL, the time now in UTC and the start of the
day the daily limits count from, and the cockpit's time zone, the forms its
times are shown in and the zone data where the system has none. The
table `CONFINED` of `test_layers.py` names the modules that import each.

## The rules of the repository

The rules of the repository,
[sections 5 to 17](../mailbox-service/architecture/rules.md), hold for
the agents too, with four differences of their own design:

- **Concurrency (7.4).** The agents run on asyncio, one event loop per
  process, not on anyio
  ([their CLAUDE.md](../../packages/mailbox-agents/CLAUDE.md)).
- **The homes of a library (7.1).** The agents talk to two upstreams,
  each in a home of its own. So httpx has two homes,
  `sources/mailbox/connecting.py` and `llm/gateway.py`, and ssl three, with
  `settings/model.py`, which reads the CA of the setup. `CONFINED`
  names them.
- **Imports through `__init__.py` (5.3).** `contract`, `records`,
  `errors`, `logbook`, `settings`, `store`, `telemetry`, `peers` and `cli` offer
  their names there, and another layer imports them through it alone,
  but `cli/session.py`, which opens the spans with `telemetry.otlp`.
  `runtime`, `llm`, `sources`, `evaluation`, `cockpit` and `serving`
  offer none, and
  their callers import the module. `test_layers.py` holds both, and
  that a name taken from an entry stands in its `__all__`. `logbook` and
  `store` offer modules there as well, such as `store.instances`.
- **The architecture test (13).** It is `tests/test_layers.py`, the
  layers and the confined dependencies, and `tests/test_layer_rules.py`,
  what a live script, an agent and a module beside the upstreams may do,
  both reading the source through `tests/layers_helpers.py`, beside
  `tests/test_code_rules.py` for the size of modules and classes (15).

The tests at the root check the agents as they check the other
packages: the boundaries (9), the module tree above (3), and the rules
for the tests (13).

## Modules

```
packages/mailbox-agents/src/benethos_mailbox_agents/
  cli/            # the console script: worker, run, backfill, report, eval,
                  # check, status, paths, health, cockpit, storage,
                  # examples, and the wiring of one session
  __main__.py     # enables `python -m benethos_mailbox_agents`
  errors/         # the error hierarchy, one module per error, its texts
                  #   masked with redact of mailbox-common
  settings/       # settings resolution, secrets from files, and where the
                  # settings file and the state files are
  logbook/        # every line on stderr as an activity of its catalogue,
                  # and what a line may never carry (docs/mailbox-agents/LOGGING.md)
  contract/       # Agent (ABC) and its two kinds Classifier and Actor,
                  # actions.py the actions, how each is taken back and
                  # what each stage carries out, Trigger, Limits,
                  # the Context an agent is handed with its protocols Model,
                  # Reader, Items and Alike, with AlikeTerms and Neighbour
                  # for the earlier decisions alike, the registry of
                  # agents, prompt loading, exemplars.py what an agent
                  # keeps for later mail to be compared with, chains.py
                  # the agents that hand a message on by keywords, read
                  # together, and what two kinds of agent share: Placed,
                  # the path of a folder, the keywords a list waits for,
                  # lists.py the list of an actor and its loader
  records/        # the models passed between layers: MessageRef, Decision,
                  # Evidence, StepResult, OpenItem, Classified and
                  # NotClassified, and what an agent sees of
                  # a mailbox: Event, MailMessage, Address, Attachment,
                  # FolderRef, Thread, SharedFile, the link to an
                  # attachment, and Headline, the subject and
                  # sender of one message. Profile, what a writer
                  # leaves for a reader from outside, SendRights and
                  # SendGrant, what the user may do to send
  sources/
    mailbox/      # the only package importing benethos_mailbox_client,
                  # imported as a whole: service.py the class Mailbox
                  # and what it reads, writing.py what it changes,
                  # asking.py how it asks, the accounts granted and
                  # the folders kept, calls.py the errors of the client as the agents'
                  # own and the wait for its limit, mappers.py its
                  # answers as records, paging.py a list page by page,
                  # connecting.py a client of its own
    versions.py   # which versions of the service the agents take
    answers.py    # an answer made sound, a record of what the API describes
    folders.py    # the folders of an account, each with its path
  llm/
    gateway.py    # the only module that talks to the model gateway,
                  # a model call, the embedding of a text and a message
                  # handed to another agent
    evidence.py   # whether a quote is in the mail the model was given
  telemetry/
    spans.py      # the spans as the rest sees them, off by default
    otlp.py       # the only module importing opentelemetry: OTLP over
                  # HTTP when an endpoint is set
  serving/
    port.py       # the only module importing uvicorn: an application
                  # on a port of its own, until the block ends
  peers/
    a2a.py        # the only module importing a2a-sdk and Starlette:
                  # the entrance over A2A, served on a port when one
                  # is set
  cockpit/        # the pages of what every agent did, read-only, started
                  # by hand: views.py what a page shows of the
                  # instances, listing.py the result list of an
                  # instance narrowed and a page at a time, and the
                  # neighbours of a message in it, addresses.py what an
                  # address narrows a list by and the addresses built
                  # from it, declared.py what an agent declares of itself,
                  # words.py the words for who decided, for
                  # an action and for a step, days.py
                  # what the page of a day shows,
                  # overview.py what the first page shows, what needs
                  # the owner over seven days, app.py the pages
                  # and the sign-in, with templates.py the only modules
                  # importing FastAPI, templates.py the only one importing
                  # Jinja2, security.py the sessions, the count of failed
                  # sign-ins and the headers, server.py the cockpit on
                  # its port, templates/ the pages, static/ a copy of
                  # the stylesheet of the service
  store/          # the state file, one database per agent on the
                  # storage of mailbox-common: store.py opens it,
                  # reader.py to read alone, shape.py what it is,
                  # catalogue.py the states a reader finds on a server,
                  # instances.py the seam of the sources of the
                  # instances of the agents, the state files the first of
                  # them, results.py the newest decision of another agent
                  # on a message, read through it, schema.py its tables, rows.py what its parts stand
                  # on, messages.py, steps.py, actions.py, items.py,
                  # calls.py, profile.py, examples.py, days.py and
                  # listing.py are a part each, examples.py the examples
                  # a later mail is compared with,
                  # days.py one day of the state for the cockpit,
                  # listing.py the messages narrowed and paged for the
                  # cockpit's list of an instance, and the neighbour
                  # before a message, file.py the
                  # old steps of the file up to schema 5 in migrations/,
                  # versions/ a module per step, revisions/ the steps
                  # from schema 5 on
  runtime/        # worker loop, what a pass takes from the feed and a
                  # backfill (feed.py), the message passes end at
                  # (stuck.py), whether an upstream is away or one
                  # message fails at it (watch.py), the accounts that
                  # do not answer (accounts.py), tick, step runner, what it
                  # shares with classify and the evaluation (calling.py), the
                  # decisions of several messages at once (ahead.py), the model
                  # calls of one message, the earlier decisions alike and
                  # their examples (alike.py), the examples embedded anew
                  # (rebuild.py), open items over the state file,
                  # the read-only mailbox, action executor, the record
                  # of each action it takes, with its write and the look
                  # after a lost answer (kinds.py), the mailbox it
                  # writes to (writer.py), what becomes of an action
                  # (outcomes.py), a keyword (keywords.py), a move
                  # (moves.py), the draft of a forward (drafts.py),
                  # its send and the grant it needs (sends.py),
                  # a message handed to another agent (handovers.py),
                  # the folders the executor may act in (places.py),
                  # the rights checked before a pass (grants.py),
                  # readiness, health, metrics, a classification for a
                  # peer, what an agent decided and did for a person to
                  # review (review.py), what a loop waits for in words
                  # (waits.py)
  evaluation/     # the gold format, the run, scoring per label and per
                  # field, the report
  agents/         # one package per agent. agent.py holds its one
                  # Agent subclass, no side effects at import. An agent
                  # that asks a model has schema.py, what it must answer,
                  # and prompts/, its system prompts as Markdown, each
                  # with a version
    counting/     # agent.py alone: it only counts
    inquiries/    # schema.py, prompts/, baseline.py the question by
                  # rules, patterns.py the domains and phrases it knows
    summarizing/  # schema.py the forms, prompts/ one per form,
                  # baseline.py the label by rules, thread.py the
                  # earlier mails of a thread
    awaiting_reply/  # schema.py, prompts/, text.py what its rules read
                  # in a mail
    categorization/  # groups.py the list of groups, by senders and
                  # topics, dimensions.py and lists.py the list of the
                  # chain, choice.py the base of a recognizer,
                  # recognizers.py and actions.py its registers,
                  # invoice.py and invoice_rules.py the recognizer
                  # invoice, alone.py a part scored alone, alike.py the
                  # recognizer by earlier decisions alike, plan.py one
                  # message through the chain, summary.py its report,
                  # schema.py, prompts/ the choice by a topic and the
                  # recognizer invoice
    filing/       # rules.py the list of keywords and folders, agent.py
                  # the actor that files by it
    forwarding/   # rules.py the list of keywords and addresses,
                  # agent.py the actor that drafts a forward by it
    handover/     # rules.py the list of keywords, agents and results,
                  # agent.py the actor that hands a message on by it
packages/mailbox-agents/tests/  # offline: REST and gateway through
                                # httpx.MockTransport
live/mailbox-agents/    # run by hand, outside testpaths, against the test
                        # account of containers/live/mailbox-agents/:
                        # agents_smoke.py read-only, categorization.py,
                        # chain.py the instances, filing.py,
                        # forwarding.py, forwarding_send.py and
                        # handover.py the actors, summarizing.py,
                        # verified.py the sender check, alike.py the
                        # earlier decisions alike, peers.py
                        # the entrance over A2A, cockpit.py the cockpit,
                        # postgres_state.py the state on PostgreSQL,
                        # gold.py the gold files from its
                        # labels, clone.py a copy of a real mailbox,
                        # agents_common/ what they share
containers/
  images/mailbox-agents/Dockerfile
  production/mailbox-agents/   # the published image, one service per
                        # agent, each behind a profile of its name, its
                        # example lists copies of config/, held equal by
                        # packages/mailbox-agents/tests/test_examples.py
  development/mailbox-agents/  # built from the checkout, against the
                        # test account of live/mailbox-agents/
  live/mailbox-agents/  # a mail server, a mailbox service and a model
                        # gateway of their own, with a test account of
                        # invented mail
config/benethos-mailbox-agents/  # .env.example and the example lists
                        # *.example.json versioned, .env local
docs/mailbox-agents/    # CONCEPT.md, the overview, and concept/, a file
                        # per topic and per agent, ARCHITECTURE.md and
                        # LOGGING.md
data/benethos-mailbox-agents/
                        # the state files and the gold set, never
                        # versioned
reports/mailbox-agents/ # evaluation reports, numbers only, versioned
assets/mailbox-agents/  # brand/icon.svg and architecture/architecture.html,
                        # the diagram of the README, and the PNGs
                        # build.py renders from them
assets/live/mailbox-agents/
                        # architecture/, the diagram of the live
                        # setup's README, rendered by the same build.py
```

## Design decisions

- **A model that reads foreign text has no tools.** Mail is written by
  strangers. The step that reads it returns a value in a fixed schema and
  nothing else, so an instruction hidden in a mail can at worst produce a
  wrong value. Acting on the value is code.
- **One process per agent, one image for all.** `worker --agent inquiries`
  runs one agent. Each has its own credentials, its own state file, its own
  health and its own restart. They share code and nothing else.
- **The mailbox service and the gateway each sit behind one home.**
  `sources/mailbox/` and `llm/gateway.py` are the only places that know
  them. The order of the layers below holds it. A home is one module,
  and becomes a package once the module reaches the size limit of the
  project, 500 lines. The other layers import the package, never one of
  its modules (decided 2026-11-30).
- **Agents are self-contained.** Prompt, schema and baseline belong to one
  agent and are never shared. What several agents need lives in `runtime/`,
  or in `contract/` and `records/` where an agent needs it.
- **State stays where it is authoritative.** Mail stays in the mailbox. The
  state file holds ids, decisions and what was done, not copies of mail.
- **A backend that is away is a normal condition.** A model may run on a
  machine that is switched off. A message then waits and is taken up again,
  and nothing is lost or decided without the model.
- **asyncio throughout** (decided 2026-11-17). The async class of the
  mailbox client, an async httpx client for the gateway, one event loop per
  process. Calls to the state are short and serialized.
- **A state can be read by another process.** A file runs in WAL mode and
  its schema is part of the concept ([state](concept/state.md)), so the
  overview of what every agent did, the [cockpit](concept/cockpit.md),
  reads the files without the agents knowing of it. Another process of the same
  user, that is: the command line sets the umask to 077, so a state file
  is readable by its owner only (decided 2026-11-17). On a server the
  agent closes its database at each start and gives the read to the
  roles it names alone ([state](concept/state.md)).
