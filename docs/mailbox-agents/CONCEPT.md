# Concept of Mailbox Agents

> **Status: beta since 2026-12-20, decided that day, with their cockpit
> experimental ([docs/EXPERIMENTAL.md](../EXPERIMENTAL.md)). The runtime and the agents `counting`,
> `awaiting_reply`, `inquiries` and `categorization` are built and run against a
> test account of invented mail. On a real mailbox, read-only and in
> `shadow`: `invoices` version 3 on 2026-11-18, `categorization` and `invoices`
> on 2026-11-22, `invoices`, `inquiries` and `awaiting_reply` in the
> versions of 0.11.0 on 2026-11-23, and the recognizer `invoice` of
> `categorization` beside `invoices` on 2026-11-25. None changed anything.
> The agent `invoices` was removed on 2026-11-25:
> its question is the recognizer `invoice` of `categorization`. The actor
> `filing` and the actor `forwarding` are built since 2026-11-27 and ran
> against the test account, and `filing` in `full` on a copy of a real
> mailbox on 2026-12-02. `forwarding` sends a forward in `full`
> where a rule asks for it since 2026-12-03. The agent `summarizing` is
> built since 2026-12-03 and ran against the test account. The
> actor `handover` is built since 2026-12-03 and checked offline and live
> through LiteLLM with `live/mailbox-agents/handover.py`
> ([handover](concept/agent-handover.md)). Since 2026-12-05 an agent
> that decides a message alone may ask the model for several at the same
> time (`MODEL_CALLS_AT_ONCE`, [runtime](concept/runtime.md)), and
> `categorization` takes the category of earlier decisions alike without
> the model where a dimension names `alike`
> ([categorization](concept/agent-categorization.md#earlier-decisions-alike-2026-12-05)).** A
> statement about another system that nobody has checked
> yet is marked **(to verify)**, and a choice that is still open is listed
> in [the agents' roadmap](../roadmap/mailbox-agents.md#open-questions) rather than written as fact.

This file is the overview: what the project is, what is in scope, its
names and the decisions that matter most. Each topic has a file of its
own in [concept/](concept/), and so has each agent. They move with the
code.

## The topics

| Topic | In short |
|---|---|
| [The mailbox service](concept/mailbox-service.md) | The upstream: rights, the change feed, what the service exposes and what is still to verify. |
| [The model gateway](concept/model-gateway.md) | The OpenAI-compatible gateway, structured output, local and hosted models. |
| [The agent contract](concept/agent-contract.md) | `Agent`, its triggers, actions and limits, the context it is handed. |
| [Runtime](concept/runtime.md) | The worker loop, the steps of a message, stages, the commands and `report`. |
| [State](concept/state.md) | The state of an agent, a file of SQLite or a database on PostgreSQL, its tables and its steps. |
| [Safety](concept/safety.md) | Untrusted mail, evidence, sender rules, reversibility, secrets. |
| [Evaluation](concept/evaluation.md) | Gold sets, scoring, reports of numbers only. |
| [Configuration](concept/configuration.md) | Every setting. |
| [Operation](concept/operation.md) | Containers, health, metrics, cost, logs. |
| [Testing](concept/testing.md) | The offline suite and the live checks. |
| [The chain of categorization](concept/categorization-chain.md) | Dimensions run one after another, recognizers and actions as registers, the keywords of a category, the stage of an entry. |
| [Chains of agents](concept/chains.md) | Agents that hand a message on by keywords: who waits for what, the sign at the end, no circle, the check across agents. |
| [Cockpit](concept/cockpit.md) | The read-only page of what every agent did, read from the state files, started by hand, a prototype: a small tool that may change or go away in any release. |
| [Peers over A2A](concept/a2a.md) | The entrance for another agent: it classifies a message by its ids, acts on nothing, tells nothing of the mail. |

## The agents

| Agent | Question | Status | Its file |
|---|---|---|---|
| `counting` | none: counts what arrives and is sent, changes nothing | built | [agent-counting.md](concept/agent-counting.md) |
| `awaiting_reply` | does this sent message wait for an answer? | built, version 2, prompt `v2` | [agent-awaiting-reply.md](concept/agent-awaiting-reply.md) |
| `inquiries` | is this a project inquiry, and what does it say? | built, version 2, prompt `v4` | [agent-inquiries.md](concept/agent-inquiries.md) |
| `summarizing` | what does this mail say, and does it ask something of the owner? | built, version 1, prompt `v1`: the forms `card`, `quotes` and `text` on one mail or with the earlier mails of its thread, its keyword after every decision (2026-12-03) | [agent-summarizing.md](concept/agent-summarizing.md) |
| `categorization` | which category of its list does the message belong to, in each dimension of the list, and what follows from it? | built, version 4: dimensions run in order, the sender rules in code, a model only for a message they do not settle and only where a category has a topic (2026-11-24), what follows from a category named in its list, the recognizer `invoice`, and instances that hand a message on by keywords (2026-11-25). Since 2026-12-03 it sets keywords alone, moving is the actor `filing`'s. An instance with the recognizer `invoice` takes the place of the agent `invoices`, removed on 2026-11-25 | [agent-categorization.md](concept/agent-categorization.md) |
| `filing` | none of its own, an actor: which folder does its list name for the keywords of the message? | built, version 1, no model, nothing of what a mail says (2026-11-27) | [agent-filing.md](concept/agent-filing.md) |
| `forwarding` | none of its own, an actor: which rule of its list fits the keywords of the message, and may its forward be drafted and sent? | built, version 2, drafts, and in `full` sends where a rule asks for it and the sender check passed, no model, nothing of what a mail says (2026-11-27, the send 2026-12-03) | [agent-forwarding.md](concept/agent-forwarding.md) |
| `handover` | none of its own, an actor: which rule of its list fits the keywords of the message, and may it be handed to the agent the rule names? | built, version 1, hands a message on over A2A in `full` with the results of the agents its list names, no model, nothing of what a mail says (2026-12-03) | [agent-handover.md](concept/agent-handover.md) |

## Beside the concept

| Document | What it holds |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | The layers, the modules and the design decisions behind them. |
| [LOGGING.md](LOGGING.md) | What an agent writes to its log, and the catalogue of every line. |
| [RELEASING.md](../RELEASING.md) | The steps of a release, in order. |
| [Roadmap of the agents](../roadmap/mailbox-agents.md) | What is built, what comes next and the open questions. |

## Purpose

A set of small agents that work on a mailbox continuously: each one looks at
mail as it arrives or leaves, decides one narrow question about it, and takes
one narrow action: a keyword or a move, which can be taken back, or a
forward, sent only where a rule asks for it. The first ones track sent mail that is still
waiting for a reply, recognise project inquiries, sum up what a mail
says, and file the mail of listed senders into folders and recognise
invoices among it. Each is a
classifier, which reads a message and answers a question about it. An
actor acts on mail by its keywords instead, without a model and without
reading what a mail says ([agent contract](concept/agent-contract.md)).

The agents reach mail only through the REST API of a mailbox service, with
its Python client `benethos-mailbox-client`. They reach a language model only
through an OpenAI-compatible gateway. Everything else is deterministic code
in this repository.

The project exists for two reasons. Mail that holds customer correspondence
should be processed by code its owner can read, on a machine its owner runs.
And a claim about how well an agent works should be a number measured
against labelled mail, not an impression.

## Scope

**In scope:** reading the change feed of the mailbox service, selecting the
messages an agent cares about, classifying a message with rules and with one
model call, two at most for `categorization`, extracting fields from it, setting and removing a keyword, moving
a message to a folder, drafting a forward and sending it through the
outbox where a rule asks for it, keeping per-agent state in SQLite or on PostgreSQL, measuring every
agent against a labelled set of mail, and exposing health and metrics.

**Out of scope (non-goals):**

- Sending other than a forward a rule asks for, and deleting mail, to
  the trash or for good.
- A model that chooses tools. No step in this project hands tools to a
  model. Work of that kind belongs to another agent, to which the actor
  `handover` hands a message over A2A
  ([handover](concept/agent-handover.md)).
- An agent framework. One call with a schema needs none
  ([model gateway](concept/model-gateway.md)).
- Talking IMAP, SMTP or a provider API. The mailbox service does that.
- Parsing MIME or decoding character sets. The mailbox service does that
  too. A mail with an HTML body alone reaches an agent with the text a
  reader sees of it, as the mail page and the MCP server show it
  ([mailbox service](concept/mailbox-service.md)).
- A conversation or session store. Every model call is a single turn
  ([state](concept/state.md)).
- A user interface to act on mail. The mailbox is the interface: a keyword
  or a folder is what a person sees, and taking a keyword off is how a
  person answers. The cockpit only shows what the agents did.

**Deliberately gated rather than excluded:** writing a reply as a draft. It
needs a right the first agents do not get, and it comes after the agents
that only read and sort have been measured. A forward as a draft is
built: the actor `forwarding` puts one into the drafts folder
(2026-11-27), and in `full` sends it where a rule asks for it, through
the outbox of the service and only to addresses a grant allows
(2026-12-03).

## Naming

The name is plural (decided 2026-11-18): the project holds several agents
on one runtime, and each process runs one of them.

| Where | Name |
|---|---|
| Display name, in the README and the brand | Mailbox Agents |
| Repository | `benethos-hub/mailbox`, folder `packages/mailbox-agents` |
| PyPI distribution | `benethos-mailbox-agents` |
| Import package | `benethos_mailbox_agents` |
| Console script | `benethos-mailbox-agents` |
| Container image | `ghcr.io/benethos-hub/benethos-mailbox-agents` |
| Settings prefix | `MAILBOX_AGENTS_` |
| Agent names | a lowercase letter, then lowercase letters, digits and `_`: `counting`, `awaiting_reply`, `inquiries` |

## What matters most

- **Shadow first.** A new agent starts in the stage `shadow`: it records
  what it would do and changes nothing. One whose prompt or model changed
  belongs there again until it is evaluated. Setting it back is the
  owner's step, and a start without it writes a warning. `suggest` sets keywords and drafts a forward, `full` also
  moves, sends and hands a message on. A change of stage on
  a real mailbox is the owner's decision ([runtime](concept/runtime.md)).
- **A model that reads mail has no tools.** It answers in a fixed schema,
  code acts on the answer ([agent contract](concept/agent-contract.md)).
- **A value needs evidence.** Every label and field carries a quote that
  code finds in the mail, word for word, before anything is done with it
  ([safety](concept/safety.md)).
- **The sender is not proof.** A domain rule and a model's choice set a
  keyword only. Since 2026-12-03 moving is the actor `filing`'s, by the
  keywords its rules name, so a keyword set by a domain rule or on the
  model's choice leads to a move where a rule of `filing` names it. The
  owner names there only keywords whose move is welcome on such a
  ground, and leaves out one meant as a mark alone. The model names a
  group of the list, never a keyword, and a held group records its
  keyword and sets none ([categorization](concept/agent-categorization.md),
  [filing](concept/agent-filing.md)).
- **Reversible, but for a send.** Every action records what was there
  before. A forward sent and a message handed over have no way back
  ([safety](concept/safety.md)).
- **Nothing of a mail in a log line, secrets never travel**
  ([safety](concept/safety.md), [LOGGING.md](LOGGING.md)).
- **Measured, not believed.** Every agent is scored against labelled mail
  beside its rules without a model ([evaluation](concept/evaluation.md)).
