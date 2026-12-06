# Roadmap: the agents, `mailbox-agents`

Part of the [roadmap](../ROADMAP.md): the agents, `mailbox-agents`,
alpha. Their concept is [docs/mailbox-agents/CONCEPT.md](../mailbox-agents/CONCEPT.md).

## Done

- **The runtime and the first agents**, done in 0.11.0: the runtime and
  the agents `counting`, `invoices`, `awaiting_reply`, `inquiries` and
  `categorization` (named `sorting` until 2026-11-25). `invoices` was
  removed on 2026-11-25, its question is the recognizer `invoice` of
  `categorization`
  ([the chain](../mailbox-agents/concept/categorization-chain.md#from-invoices)).
  The others are each described in its file under
  [concept/](../mailbox-agents/concept/). All of it ran on the test
  account of invented mail. On a real mailbox, read-only and in
  `shadow`: `invoices` version 3 on 2026-11-18, `categorization` and
  `invoices` on 2026-11-22, and `invoices`, `inquiries` and
  `awaiting_reply` in the versions of 0.11.0 on 2026-11-23, and the
  recognizer `invoice` beside `invoices` on 2026-11-25. None changed
  anything.
- **A topic of a group, `categorization` version 2**, done 2026-11-24:
  it also assigns a message by the topic of a group, a line of the owner
  that a model is given, where no sender rule settles it. Its choice is
  recorded only, unless the group acts on it
  ([categorization](../mailbox-agents/concept/agent-categorization.md)).
- **The chain, `categorization` version 3**, done 2026-11-25: a list of
  dimensions run one after another, each category found by its sender,
  its topic or a recognizer of a register, and what follows from it
  named beside it, a keyword, a move, a folder below, by priority and
  with a stage per entry
  ([the chain of categorization](../mailbox-agents/concept/categorization-chain.md)).
- **Instances that hand a message on, and spans**, done 2026-11-25:
  several instances of `categorization` hand a message on by keywords,
  each with a list and a state file of its own, and the command `check`
  names lists that set each other off
  ([the chain](../mailbox-agents/concept/categorization-chain.md#8-instances-that-hand-a-message-on)).
  Each agent can export spans over OpenTelemetry
  ([operation](../mailbox-agents/concept/operation.md)).
- **Peers over A2A**, done 2026-11-25: an agent answers another agent
  over A2A how it classifies a message, read only, behind a token
  ([peers over A2A](../mailbox-agents/concept/a2a.md)).
- **Classifiers and actors, `filing` and `forwarding`**, done
  2026-11-27: an agent is a classifier or an actor. The first actor,
  `filing`, files mail into folders by its keywords, by a list, with no
  model and nothing of what a mail says
  ([filing](../mailbox-agents/concept/agent-filing.md)). The second,
  `forwarding`, drafts a forward of mail by its keywords, to the
  addresses of its list
  ([forwarding](../mailbox-agents/concept/agent-forwarding.md)).
- **The cockpit**, done 2026-11-27: the command `cockpit` shows what
  every agent did on read-only pages, read from the state files by a
  process of its own, started by hand and behind a secret, as a
  prototype ([cockpit](../mailbox-agents/concept/cockpit.md)). Since
  2026-12-03 it has a page of each day as the daily overview, with no
  model and not delivered: what every instance did that day, and the
  cards of `summarizing`. Since 2026-12-06 its first page is an overview
  of the last seven days in the owner's time zone: what needs the owner,
  the nearest day first, what waits for a sender check that did not
  pass, what failed, what was done and the agents in one line. The
  table of the instances is at `/agents`.
- **The state on PostgreSQL**, done 2026-11-27: the state of an agent
  can lie on PostgreSQL, in a database of its own for each agent and
  instance, on the storage layer of `mailbox-common` the service stands
  on as well. The agent closes its database to every other role at each
  start and gives the read to the roles it names. `storage provision`
  makes the role and the database, `storage move` copies a state file
  over, `status`, `paths`, `health` and `report` read either, and the
  cockpit reads the servers it names with a role of its own. The mailbox
  service closes its own database the same way. Checked by the suites
  against PostgreSQL in the CI, its live check:
  `live/mailbox-agents/postgres_state.py`
  ([state](../mailbox-agents/concept/state.md)).
- **On a copy of a real mailbox**, 2026-12-02: the actor `filing` ran
  in `full` on a copy of a real mailbox
  ([filing](../mailbox-agents/concept/agent-filing.md)), and the sender
  check was counted there
  ([forwarding](../mailbox-agents/concept/agent-forwarding.md)).
- **Keywords alone, `categorization` version 4, and the sender check**,
  done 2026-12-03: `categorization` sets keywords alone, and the actor
  `filing` moves by them
  ([filing](../mailbox-agents/concept/agent-filing.md)). Since the same
  day a group or a category can ask for a passed sender check with
  `"sender_check": "required"`: its keyword is then set only for mail
  whose sender the receiving server verified
  ([categorization](../mailbox-agents/concept/agent-categorization.md#5-the-sender-is-not-proof)).
- **`forwarding` sends**, done 2026-12-03: a forward in `full` where a
  rule of its list asks for it and the sender check passed: the draft it
  made, through the outbox of the service, once per message, only to
  addresses a grant of its user names with a number a day. The end of
  each send is followed, and a live check sends inside the setup's own
  mail server.
- **The agent `summarizing`**, done 2026-12-03: it sums up what a mail
  says and whether it asks something of the owner: a card of a gist,
  what is asked, by when and for how much, or up to three passages of
  the mail, each value with its quote, read in the cockpit. Its keyword
  after every decision lets a later part of a chain wait for it
  ([summarizing](../mailbox-agents/concept/agent-summarizing.md)).
- **Chains of agents**, done 2026-12-03: `check` reads several agents
  together, each with its settings file, and names each circle of
  agents that set each other off by keywords, from what every agent says
  it sets and waits for
  ([chains of agents](../mailbox-agents/concept/chains.md)).
- **The actor `handover`**, done 2026-12-03: it hands mail to another
  agent over A2A by its keywords, with the results of the agents its
  list names, read from their states, and the text of the mail and links
  to its attachments where a rule names them, in `full` alone and once
  per message and agent
  ([handover](../mailbox-agents/concept/agent-handover.md)). Checked
  live through LiteLLM on 2026-12-03: a refusal of the agent behind it
  comes back as `500` and is asked again as a call without an answer.
- **A spent budget of the gateway key**, done 2026-12-04: an agent
  waits as for a gateway away until the budget is raised or renewed,
  and `status` says since when and why ([the model gateway](../mailbox-agents/concept/model-gateway.md)).
- **Model calls at once**, done 2026-12-05: for an agent that decides a
  message alone, `MAILBOX_AGENTS_MODEL_CALLS_AT_ONCE` above 1 reads and
  decides that many due messages at the same time, and what changes a
  mailbox stays one at a time, in the order of the queue
  ([runtime](../mailbox-agents/concept/runtime.md)). Measured on
  2026-12-05 and, with a raised pace of the account, on 2026-12-06.
- **Earlier decisions alike**, done 2026-12-05: a dimension of
  `categorization` may name `alike`: a new mail is compared by an
  embedding with the mails the model decided before in that dimension,
  and takes their category without a call when enough of them are alike
  and agree. The examples lie in the state, on SQLite and on PostgreSQL
  alike. It starts measuring only: every mail goes to the model until
  the control share is lowered
  ([the chain](../mailbox-agents/concept/categorization-chain.md#3-one-message-through-the-chain)).
  `examples rebuild` embeds the examples anew after a change of the
  embedding model.

## Open

- **On a real mailbox**: each agent in `shadow` on its owner's account,
  measured against a gold set of labelled mail
  ([evaluation](../mailbox-agents/concept/evaluation.md)), then
  `suggest`, then `full`. Each change of stage is the owner's decision.
  What ran so far on a real mailbox and on a copy of one is under
  Done.
- **Embeddings**: recognising a repeated inquiry by embeddings, stored
  in the state file. Categories by earlier decisions alike are built
  (2026-12-05), the inquiry is not.
- **Reply drafts**: an agent that drafts a reply to a mail, for the
  owner to read and send.

Ideas not scheduled: newsletters to a folder by the `List-Unsubscribe`
header, a keyword for mail that names a deadline (`summarizing` reads
"by when" into its card since 2026-12-03 and sets no keyword for it), a
mark for mail from authorities.

## Open questions

1. **How the daily overview reaches the owner.** Since 2026-12-03 the
   cockpit has a page of each day, with no model: per instance what it
   took up, decided and failed, its actions by how they ended, and the
   cards of `summarizing` ([cockpit](../mailbox-agents/concept/cockpit.md)),
   and since 2026-12-06 an overview of what needs the owner as its first
   page. It is a page alone and is not delivered. A mail or a push note
   is left out for now (2026-12-06). A mail to the owner's own
   address, from a user that may send there and nowhere else, or a draft,
   is not decided.
2. **Automatic answers.** The agents read no header of a message, so
   `Auto-Submitted` is not read. `awaiting_reply` uses a heuristic on
   sender and subject (decided 2026-11-17) and the evaluation counts what
   it misses.

The questions of keywords per provider and of grants narrowed to
folders are answered by measurements of 2026-11-29, kept in
[the mailbox service](../mailbox-agents/concept/mailbox-service.md).
