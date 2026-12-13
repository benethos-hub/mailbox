# Concept: the agent `categorization`

Part of the [concept](../CONCEPT.md).

> **Status: version 4 built (2026-12-03): the agent sets keywords alone
> and moves no mail. The actor [`filing`](agent-filing.md) moves mail by
> its keywords. Version 3 (2026-11-25) brought the dimensions run one after
> another and what follows from each category, see
> [the chain of categorization](categorization-chain.md). It ran in `shadow` and in `full`
> on the test account. Version 2, its choice by a topic, was measured
> there on 2026-11-24 against the invented mail of the live setup
> (`reports/mailbox-agents/categorization/`). Version 1, by the sender alone, ran in `shadow` and in
> `full` on the test account, and on a real mailbox on 2026-11-22,
> read-only and in `shadow`, and changed nothing. Version 3 ran as
> the recognizer `invoice` beside `invoices` on the owner's mailbox on
> 2026-11-25, read-only and in `shadow`. A run on the owner's account is
> the owner's decision, in `shadow` first.** Its purpose: the mail of providers such as a shop,
> a hoster or a bank gets a keyword of its own, and one keyword may
> mark several, such as all banks. With a topic, mail of a project, a
> customer or a kind, such as applications, finds its keyword by what it
> says. Where a keyword sends the mail, the list of `filing` says.

**Its name.** Until 2026-11-25 the agent was named `sorting`, and on
that day it was decided to name it `categorization`. Its state file,
setting, default keyword, metrics and reports took the new name. Mail
it marked with `agent-sorted` keeps that keyword. Since 2026-12-04 a
state file of the former name, `sorting.db`, is no longer noticed: the
agent starts its own beside it, and `status` does not name it.

**Question:** does this message in the inbox belong to a listed group, by
its sender or by what it says, and which keyword is the group's? With a
list of dimensions: which category of each dimension does it belong to,
and which keywords follow from it ([the chain](categorization-chain.md))?

This file describes a list of `groups`, which the chain reads as one
dimension called `group`, each group a category that sets its keyword.
What a list of dimensions adds, several keywords per category, a stage
per entry, mail that arrives in a folder, stands in
[the chain of categorization](categorization-chain.md).

| | |
|---|---|
| Triggers | `message.created` in the inbox, and `backfill` for older mail |
| Baseline | the sender rules of the list |
| Model | one call for a message no sender rule settles, when a group has a topic: the group or `none`, one quote |
| Actions | `add_keyword`, for the keyword of the group and, with `mark_done`, for its own |
| Keyword | `agent-categorized` with `mark_done`, see section 3 |

## 1. Moving is the actor `filing`'s (2026-12-03)

Until 2026-12-03 a group named a folder, and `categorization` moved its
mail there. Since then a group names a keyword, and the actor `filing`
moves the mail by its keywords ([`filing`](agent-filing.md)). A list
that still names a folder, `by_topic`, `priority`, `move` or
`move_below` is refused, and the message names the place and says where
moving went. It never names the value.

From 2026-11-18 two agents shared the work of invoices: `categorization`
moved by the sender, and the agent `invoices` asked afterwards whether a
message is an invoice. Since version 3 a list asks that question itself,
with the recognizer `invoice` ([the chain](categorization-chain.md)).
`invoices` was removed on 2026-11-25. An instance such as `bookkeeping`
recognises the invoice and sets a keyword, and `filing` files it:

```
Inbox
Bank/
CloudHost/
  Invoices/
Telco/
  Invoices/
```

## 2. The list

A JSON file named in `MAILBOX_AGENTS_CATEGORIZATION_FILE`, not versioned. An example
of it is versioned as `config/benethos-mailbox-agents/categorization.example.json`.

```json
{
  "groups": [
    {"name": "Bank", "keyword": "agent-partner-bank",
     "senders": ["*@bank-one.example", "service@bank-two.example"],
     "hold": true},
    {"name": "CloudHost", "keyword": "agent-partner-cloudhost",
     "senders": ["*@cloudhost.example"]},
    {"name": "Project Alpha", "keyword": "agent-project-alpha",
     "senders": ["*@client.example"],
     "topic": "Mail about the project Alpha: the offer, the weekly status, the acceptance"},
    {"name": "Applications", "keyword": "agent-applications",
     "topic": "Applications and CVs of people who want to work with the owner"}
  ]
}
```

| Field | Meaning | Rule |
|---|---|---|
| `name` | what `report` and the decision call the group | unique, case aside, no space at its ends, not `none` in any case. For a group with a topic one line, without control characters |
| `keyword` | the keyword its mail gets | required. `agent-` in front, then lower case letters, digits and dashes. Unique |
| `senders` | who belongs to it | optional. A rule belongs to one group, or to several that each have a topic |
| `topic` | one line on the mail that belongs to the group, which the model is given (2026-11-24) | optional. 1 to 300 characters, no space at its ends, no line break, no control character. At most 50 groups have one |
| `hold` | section 5 | optional, `false` when left out |
| `sender_check` | section 5: `required` sets the keyword only for a mail whose sender check passed | optional, `off` when left out |

Beside `groups` the list takes `mark_done`, `false` when left out: with
`true` the agent sets its own keyword on each message it decided
(section 3). A list without it keeps its version.

A group names senders, a topic or both. One keyword may serve several
groups only through a list of dimensions, where a category names its
keywords freely.

**A list that could never work is refused (decided 2026-11-18).** A group
named `none` would share the label of a message in no group, and
`report` would leave it out. A domain with an empty name, such as
`*@.shop.example`, `*@shop..example` or `a@b.example.`, matches no
sender. A group with neither senders nor a topic, one rule in two groups
when one of them has no topic, and more than 50 groups with a topic are
refused as well (2026-11-24). Each is named by its group, and a rule by
its place too. A message never quotes a topic.

### Sender rules

| Kind | Written | Covers |
|---|---|---|
| address | `service@bank-two.example` | that address |
| pattern | `*@cloudhost.example`, `mailbox*@telco.example` | every address of that domain the `*` fits. `*` stands before the `@` |
| pattern for subdomains | `*@*.shop.example` | every address of every subdomain of `shop.example`, not of `shop.example` itself |
| domain | `cloudhost.example` | refused, see below |

- Case is ignored.
- An address longer than 320 characters, more than the mail standards
  allow, matches no rule (2026-11-20). A pattern is matched in time
  linear in the length of the address, so the limit only bounds that
  time.
- The most specific rule wins: an address before a pattern before a
  pattern for subdomains.
- Two groups whose rules of the same kind both match leave the sender
  unmatched. Nothing is guessed. A pattern with letters before the `*` is
  of the same kind as one without: `mailbox*@telco.example` in one group
  and `*@telco.example` in another leave every sender the first covers
  unmatched, always.
- A pattern covers one domain. The subdomains are a rule of their own,
  `*@*.domain` for all of them (decided 2026-11-18). Such a rule is no less
  trusted than `*@domain`, since the sender is not authenticated anyway,
  only broader.
- The domain after `*.` has two names at least: `*@*.example` is refused
  as too broad. Whether two names are a registered domain, such as
  `co.uk`, is not checked.

### A topic (decided 2026-11-24)

A topic is one sentence of the owner on the mail that belongs to the
group, such as `Mail about the project Alpha: the offer, the weekly
status, the acceptance`. It is part of the prompt: the fixed text of the
prompt is versioned in the agent (`prompts/system.v1.md`), and under it
stand the name and the topic of each group to choose from. So the
sentence is configuration, and how well the agent chooses depends on how
it is written. The repository measures the fixed text on invented mail
(section 9). How a list of the owner works, the owner measures, in
`shadow` first.

- One line, at most 300 characters, and at most 50 groups have one, as
  every topic to choose from goes into each call.
- The name and the topic of each group to choose from go to the model
  with every call. With a hosted model they leave the machine: write
  nothing into them that should not.
- A changed topic changes the list, and with it the version of every
  decision (section 3): the messages are decided anew.

### Senders and topic together (decided 2026-11-24)

The sender rules come first, in code. The model is asked only where they
do not settle it.

| The sender matches | Who decides |
|---|---|
| a rule of one group | the code: that group, no call, whether the group has a topic or not |
| rules of several groups alike, each with a topic | the model, among these groups |
| rules of several groups alike, one without a topic | nobody: no group, as with version 1, no call |
| no rule | the model, among every group with a topic. No group has one: no group, no call |

**A domain rule is refused (decided 2026-11-18).** The message says to
write `*@domain` or `*@*.domain`.

### Earlier decisions alike (2026-12-05)

A dimension with categories with a topic may name `"alike": true`. Then
a new mail is compared with the mails of the dimension the model decided
before, and when enough of them are alike and agree, it takes their
category without a call to the model
([the chain](categorization-chain.md#3-one-message-through-the-chain)).
It needs `MAILBOX_AGENTS_EMBEDDING_MODEL`, an alias of an embedding model
at the gateway, and runs only in `decide`.

- **What is kept as an example**: a category or `none` the model chose
  among every category of the dimension with a topic, for a sender that
  matches no rule. A choice among the groups one sender matches is not
  kept: it would settle the mail of another sender among choices the
  model never had for it.
- **Only where topic would ask.** For a sender that leaves no category
  to choose, such as one that matches a group without a topic beside
  others, alike embeds nothing and settles nothing: the mail keeps its
  `ambiguous`, as without alike.

- **It measures first.** `MAILBOX_AGENTS_ALIKE_CHECK_PERCENT` is 100 by
  default: every mail goes to the model, and `report` says how often the
  model decided as the earlier decisions had. Lower it once that is
  enough.
- **The threshold belongs to the embedding model.** 0.85 was measured
  for Qwen3-Embedding-4B. After a change of the embedding model, run
  with the control share at 100, read the agreement, set
  `MAILBOX_AGENTS_ALIKE_THRESHOLD` for that model, and only then lower
  the share.
- **The stock starts anew** when the topics of the dimension change, as
  the earlier decisions answered other topics, and when the alias of the
  embedding model or the length of its vectors changes. The model key of
  an example is the name the gateway reports with the number of
  dimensions, and LiteLLM reports the alias. So a new embedding model
  gets a new alias: behind the same alias it goes unnoticed, and vectors
  of two models are compared, which find no neighbour above the
  threshold ([model gateway](model-gateway.md)). A changed threshold, number of neighbours or share
  changes no version: they are settings, not part of the list.
- **Filling it again.** After a change of the embedding model,
  `examples rebuild --agent categorization` embeds the mails of the
  examples anew and keeps their categories, with no chat call
  ([runtime](runtime.md#commands)). After a change of the topics the old
  categories do not hold: under the new version of the list `backfill`
  decides the mail of the recent days anew, at a chat call a mail.
- Each pass keeps the newest `MAILBOX_AGENTS_ALIKE_EXAMPLES` per
  dimension, for `MAILBOX_AGENTS_ALIKE_RETENTION_DAYS`.

### When the list is read

- Once, at the start of the agent. A wrong list stops the start and
  `status` names what is wrong. A wrong rule is named by its group and
  its place in the group's list, `group 'Bank', sender 2`, never by
  itself, as a rule often names a person (decided 2026-11-18).
- A changed list takes effect at the next start. It is new work: the
  decision is stored under a version made from the list, see section 3.
- `categorization` reads and matches it with code of its own, which no other
  agent shares.

## 3. What happens to a message

| The message | What happens | State |
|---|---|---|
| is not in the inbox | nothing | `skipped` |
| is in the inbox and carries the agent's own keyword | nothing | `skipped` |
| is in the inbox, no rule matches its sender | nothing. `report` counts the sender | `done`, label `none` |
| is in the inbox, rules of two groups match alike | nothing. `report` names it as ambiguous | `done`, label `none` |
| is in the inbox, one group matches | the group's keyword | `done`, label the group |
| the same, the group is held | the keyword is recorded, not set | `done`, label the group |
| the same, the group asks for a passed sender check and the mail's did not pass | the keyword is recorded, not set | `done`, label the group |
| is in the inbox, the model chooses a group and its quote is found | as for one group by its sender | `done`, label the group |
| is in the inbox, the model chooses a group and its quote is not found in the mail | nothing | `decided`, the decision refused for its evidence |
| is in the inbox, the model answers `none` | nothing. `report` counts the sender when no rule matched it | `done`, label `none` |
| is in the inbox, a call is due and the gateway is away | nothing yet. A message a sender rule settles goes on | `pending` |
| is in the trash, junk or spam | nothing, as it is not in the inbox | `skipped` |

A message the owner moved out of the inbox is the owner's choice and
stays as it is.

**The keywords.** A group names one keyword, and the runtime sets only
the keywords of the list, each with `agent-` in front, and refuses any
other ([the chain](categorization-chain.md)). With `"mark_done": true`
the agent sets its own keyword too, `agent-categorized` by default,
after every decision, so the next instance of a chain knows the message
was decided. A message in the inbox that carries it is left alone. The
name has no `$` in front, as IMAP registers such keywords with meanings
(`$Junk`, `$label1`), and it carries the prefix `agent-` of the
[agent contract](agent-contract.md), which no mail client or other tool
is known to use. `MAILBOX_AGENTS_KEYWORD` names another.

### By stage

| Stage | Keyword |
|---|---|
| `shadow` | recorded |
| `suggest` | set, but for a held group and for a group whose sender check the mail did not pass |
| `full` | set, but for a held group and for a group whose sender check the mail did not pass |

The stages are those of the [agent contract](agent-contract.md).

### What is stored

- The decision by a sender rule: the label is the name of the group or
  `none`, its source is `baseline`, its details say whether one group,
  none or two alike matched, the kind of rule, and whether the group is
  held. No quote and no sender is stored. It is stored under an empty
  model alias when no group has a topic.
- The decision by the model: its source is `model`, the label the name
  of the group or `none`, the quote its evidence, as the
  [state](state.md) keeps quotes. Its details say `match` `topic` or
  `none`, `among` `senders` or `all`, and whether the group is held.
  `none` carries no quote.
- The decision by earlier decisions alike: its source is `baseline`,
  its details say `match` `alike`, how many neighbours agreed, the least
  similarity among them, the id of the nearest, `named` `yes` when a
  rule names the sender, and whether the group is held. `report` lists
  a sender it left in `none` and no rule names among the candidates for
  the list, as one the model left there.
- **The version of the decision is the prompt and the list (decided
  2026-11-18, the prompt since 2026-11-24).** It is `v1-list-` and the
  first 12 hex digits of the SHA-256 of the list as read, in JSON with
  sorted keys. A group without a topic is read without `topic`. A changed
  list, a sender, a keyword, `hold`, `sender_check` or a topic, gives a
  new version, and
  a message taken up again, as by `backfill`, is decided anew under it.
  So the label, the details and `report` follow the list the message was
  acted on with. The rules of the baseline run anew under the new
  version too, so `report` shows the baseline of the same list as the
  decision.
- The group is looked up again when the agent acts, against the list as it
  is then: by the sender, so a sender added to the list reaches older
  mail through `backfill`, or by its name, for a group the model chose.

## 4. Folders

`categorization` makes no folder and moves no message since 2026-12-03.
`status` names no folder for it. The folders a keyword leads to are
those of the list of [`filing`](agent-filing.md), which makes them.

## 5. The sender is not proof

From is not authenticated. An exact address is forged as easily as a
pattern: the kinds of rule differ in how much they cover, not in how far
they can be trusted. A keyword named after a bank makes a forged mail
look genuine, and `filing` moves it into the bank's folder.

What would settle it is the result of the receiving server's check of the
sender (SPF, DKIM, DMARC), which the server writes into the message. The
agents read no header of a message: `get_message` names none, and they do
not fetch the raw source. Since 0.8.0 the mailbox service names that result for each message as
`sender_check`, and `unknown` for an account without the name of its
receiving server set (measured 2026-11-19 on the test account).
The actor `forwarding` reads it, and since 2026-12-03 `categorization`
does too.

**A group can ask for a passed sender check (2026-12-03)**:
`"sender_check": "required"` sets its keyword only for a mail whose
`sender_check` is `pass`. For a mail whose check is `fail` or `unknown`
the keyword is recorded as `shadow` records it, whatever the stage of the
agent, and `report` counts it as recorded. The decision stays the same:
only what follows from it waits for the check. A category of a chain
takes the field as well. Left out, or `off`, nothing changes, and the
list keeps its version. An account without the name of its receiving
server set names every mail `unknown`: `status` says so once per account
for an agent with such a group.

**Measured on 2026-12-03** with `live/mailbox-agents/verified.py` in the
live setup: of five mails of CloudHost the invoice that passed got the
keyword, and two forged mails stayed without it, one whose entry of the
account's server said `dmarc=fail` (`fail`) and one with `dmarc=pass`
under another server's name (`unknown`). The same list without the field
set the keyword on all five.

**A group can be held (decided 2026-11-18)**: `"hold": true` records its
keyword as `shadow` does, whatever the stage of the agent, and `report`
shows it. It is meant for a group whose keyword would lend trust and for
which no check helps. Left out, a group is not held.

**What the model chooses is not proof either (2026-11-24).** The model
names a group of the list, never a keyword, and only a group among those
to choose from. Its quote must be found in the mail, not in the topics.
A held group stays held. The risk that remains: a message that only
names a project, such as a stranger's offer that mentions it, gets the
project's keyword.

## 6. Settings

| Setting | Meaning |
|---|---|
| `MAILBOX_AGENTS_CATEGORIZATION_FILE` | the list of section 2. Required |
| `MAILBOX_AGENTS_GATEWAY_URL`, `MAILBOX_AGENTS_GATEWAY_KEY`, `MAILBOX_AGENTS_MODEL` | required once a recognizer of the list asks a model, a category with a topic or one naming `invoice`, else not read (2026-11-25) |
| `MAILBOX_AGENTS_EMBEDDING_MODEL` | required once a dimension names `alike`: a list with it and without the setting stops the start (2026-12-05) |
| `MAILBOX_AGENTS_ALIKE_THRESHOLD`, `_NEIGHBOURS`, `_CHECK_PERCENT`, `_EXAMPLES`, `_RETENTION_DAYS` | how earlier decisions settle a dimension with `alike` ([configuration](configuration.md)) |

The stage, the accounts and the rest are the settings of every agent
([configuration](configuration.md)).

## 7. Which mail (decided 2026-11-18)

New mail as it arrives, and older mail only through `backfill --days N`, in
`shadow` first.

## 8. Report

- Per group: how many messages got their keyword, how many had it
  recorded, held, or were only sorted, for a group whose keyword was
  not asked for.
- The senders in no group that wrote most often, as candidates for the
  list. A sender the list names in several groups with a topic, whose
  message the model left in `none`, is no candidate.
- The messages left alone because two groups matched.

## 9. Evaluation

The sender rules are code, and the tests on invented mail cover them.
The choice by a topic is measured as the other agents are: a gold set
whose label is the name of the group or `none`, in the existing gold
format, the model and the rules side by side, the existing scoring. The
rules alone, the baseline, are the sender rules, so the report shows what
the topics add. The report names `none` and nothing else: each group
becomes `label-<n>` there, as a group's name is the owner's own text and
a report is versioned (decided 2026-11-19). The repository measures the
fixed text of the prompt on the invented mail of the test account
([testing](testing.md)). A list of the owner is measured on the owner's
mailbox, in `shadow`.

## 10. Tests, all on invented mail

1. Each row of the table in section 3.
2. Each row of the stage table.
3. Address before pattern, two groups alike, case ignored.
4. A wrong list: each rule of section 2 broken once, a domain rule among
   them, and each field that is gone since 2026-12-03.
5. A sender added to the list reaches a message decided before.
6. No model call is made and no call is counted for a list without a
   topic, nor for a sender one rule settles.
7. A held group in `full` sets no keyword.
8. A topic: each rule of section 2 broken once, and the groups to choose
   from in each row of the table "Senders and topic together".
9. A quote not in the mail, or only in a topic, is not acted on. `none`
   needs no quote and does nothing.
10. The schema sent names only the groups to choose from and `none`, the
    prompt a line for each of them and no other.
11. A gateway that is away leaves the message that needs it `pending`,
    and a message a sender rule settles goes on in the same pass.
12. No log line names a group or a topic.

On the live setup, `live/mailbox-agents/categorization.py` runs the agent in `shadow` and in
`full` on the test account ([testing](testing.md)).

## 11. What was decided against

- **Categories inside `categorization` as on 2026-11-18, one agent that sorts
  and recognises invoices.** Replaced on 2026-11-25 by the chain:
  dimensions with categories, each with its recognizer, and the actions
  beside them ([the chain](categorization-chain.md)). The agent `invoices`
  stayed until the recognizer `invoice` in the chain reached its numbers on
  the gold set and a run in `shadow` on the owner's mailbox fitted, and
  was removed on 2026-11-25.
- **Rules by words in the subject or the text, without a model.** A list
  of words is a weaker topic, and a stranger writes them as easily.
- **A group that forwards a message.** Not built (2026-11-24). A
  hand-over to another agent is built since 2026-11-25, by keywords
  between instances
  ([the chain](categorization-chain.md#8-instances-that-hand-a-message-on)).
  Forwarding is the actor [`forwarding`](agent-forwarding.md)'s.
- **A gold item that names a keyword.** The keyword follows from the
  group and the list, and the gold format has no place for it.
