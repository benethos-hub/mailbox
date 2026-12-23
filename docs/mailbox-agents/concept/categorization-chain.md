# Concept: the chain of `categorization`

Part of the [concept](../CONCEPT.md).

> **Status: built in `categorization` version 3 (2026-11-25), with instances that
> hand a message on by keywords, checked on the test account of the live
> setup. Keywords alone since version 4 (2026-12-03). Its recognizer
> `invoice` ran on the owner's mailbox on 2026-11-25, read-only and in
> `shadow`.** A list of `groups` alone is read as one dimension.

The agent [categorization](agent-categorization.md) sorts a message in steps. Each step,
a dimension, puts it into one of its categories, such as the partner of a
mail and then its kind. What follows from a category is named beside it:
the keywords the message gets. So the list says which mail is what, and
apart from that how it is marked (decided 2026-11-25). Since 2026-12-03
the chain moves no mail. The actor [`filing`](agent-filing.md) moves it
by these keywords.

## 1. Recognizers and actions

The chain has two kinds of parts. A **recognizer** reads a message and
answers a category, or `none`. It may ask the model and changes nothing.
An **action** turns a category into requests for the runtime. It reads no
mail and asks no model. It sees the decision and where the message lies,
its folders and its keywords, never its subject, its sender or its text.
So no part that asks a model writes, and no part that writes reads what a
mail says. The executor of the runtime stays the lock on what is done
([agent contract](agent-contract.md)).

| Recognizer | Reads | Asks the model |
|---|---|---|
| `sender` | the sender rules of the categories, as in [categorization](agent-categorization.md#sender-rules) | no |
| `keyword` | the keywords a message carries: the category whose `keywords` it all carries, the one that names most when several do | no |
| `alike` | the earlier decisions of `topic` in the dimension whose mails are alike this one, for a dimension that names `alike` (2026-12-05). It answers in place of `topic` | no, an embedding of the mail once per message |
| `topic` | the topics of the categories the sender rules leave open | once per dimension |
| `invoice` | whether the message is an invoice, with the prompt `v5` the agent `invoices` asked with | once, for a dimension with a category that names it |

| Action | Value | Primitives |
|---|---|---|
| `keyword` | a keyword `agent-` and lower case letters, digits and dashes | `add_keyword` |

The actions `move` and `move_below` are gone since 2026-12-03. A list
that names one is refused, and the message says that `filing` moves.

### Adding one in code

Both kinds are registers in the agent's package (decided 2026-11-25).
Another recognizer is a subclass of `Recognizer` of
`agents/categorization/choice.py`, in `recognizers.py` or a module of its
own as `invoice.py`, with a `name`, a `version`,
`asks_model(dimension)`, `applies(dimension)`, and `baseline` or
`decide`, which answer a `Choice`: the category or `none`, the details to
record, the quote when the model chose. It goes into `RECOGNIZERS` of
`recognizers.py`, and a
category names it in `recognize`. Its version becomes part of the version
of the decision, so a new one is new work. Another action is a subclass of
`ChainAction` in `agents/categorization/actions.py` with a `name`, a pydantic
model `params` of its value, the `primitives` it asks for, and
`requests(params, placed, held=..., why=...)`. It goes into `ACTIONS`, and
an entry of `then` names it. A primitive the contract does not have yet
goes into the [agent contract](agent-contract.md) first, with how it is
taken back.

Recognizers and actions from other packages, through entry points, are
not part of it: the registers are cut so they can be added later without
a change to the rest (decided 2026-11-25).

## 2. The list

```json
{
  "on": {"arrival": "inbox"},
  "dimensions": [
    {"name": "partner", "categories": [
      {"name": "Bank", "senders": ["*@bank.example"],
       "then": [{"keyword": "agent-partner-bank"}]},
      {"name": "Hosting", "senders": ["*@hosting.example"],
       "then": [{"keyword": "agent-partner-hosting"}]}
    ]},
    {"name": "kind", "when": {"partner": ["Bank", "Hosting"]}, "categories": [
      {"name": "Invoice", "topic": "Invoices of a provider for a service the owner pays",
       "then": [{"keyword": "agent-invoice"}]},
      {"name": "Notice", "topic": "Notices of a provider about a change of its terms",
       "then": [{"keyword": "agent-notice", "stage": "suggest"}]}
    ]}
  ]
}
```

| Field | Meaning | Rule |
|---|---|---|
| `on.arrival` | which mail the list takes up: `inbox`, or `folders` for mail that arrives in a folder without a role as well (section 5) | `inbox` when left out, none when `on` names `keywords` alone |
| `on.keywords` | the keywords the list waits for, a `*` at the end for every keyword it starts (section 8) | none of the keywords the list sets itself |
| `mark_done` | the agent's keyword after every decision, `none` included (section 8) | `false` when left out |
| `dimensions` | the dimensions in the order they run | 1 to 4. Their recognizers ask the model twice at most, each once per message |
| `name` of a dimension | what the decision and `report` call it | lower case letters, digits and `_`, a letter first, unique. Not `label` for a later one than the first: the evidence of the first is kept under that name, and one would back the other (2026-12-23) |
| `when` | the categories of earlier dimensions it runs after, `none` among them | each name an earlier dimension, each category one of it |
| `categories` | its categories | one at least |
| `alike` of a dimension | `true`: earlier decisions of the model alike a mail may settle the dimension before `topic` asks (2026-12-05) | `true` or left out. Only for a dimension with a category with a topic, and it needs `MAILBOX_AGENTS_EMBEDDING_MODEL`. A list without it keeps its version |
| a category | `name`, `senders`, `topic`, `hold`, `sender_check` as a group of [categorization](agent-categorization.md#2-the-list), and `keywords`, `recognize`, `then` | it names senders, a topic, keywords or a recognizer. Its name is unique in its dimension. `priority`, `by_topic` and a folder are refused since 2026-12-03 |
| `keywords` of a category | the keywords a message carries, all of them, for the recognizer `keyword` | lower case letters, digits and dashes |
| `recognize` | a recognizer of section 1 | one of the register |
| `then` | what follows from it, each entry one action with its value, and a `stage` | optional |
| `stage` of an entry | the stage it runs in at most: `shadow`, `suggest`, `full` (section 4). `keyword`, the former word of `suggest`, is refused since 2026-12-04 | the stage of the agent when left out |

A list of `groups` alone is read as one dimension called `group`, each
group a category whose `then` sets its keyword. A list names `groups` or
`dimensions`, never both.

A wrong list stops the start, and the message names the dimension and the
category, never a rule, a topic or a keyword.

## 3. One message through the chain

The dimensions run in order. A dimension whose `when` does not hold for
the categories found before it does not run. In a dimension the
recognizers without a model run first, in the order of the register, and
the first that settles it decides. The recognizers with a model run only
when none did, in `decide` and not in `baseline`.

**Earlier decisions alike (2026-12-05).** In a dimension that names
`alike`, the recognizer `alike` runs in `decide` after the rules and
before `topic`, though it asks no chat model. It asks the runtime for the
earlier decisions of `topic` in the dimension whose mail is at least
`MAILBOX_AGENTS_ALIKE_THRESHOLD` alike this one, by the text the model
reads. The mails of the same thread do not count, as a reply quotes the
mail before it. When the nearest `MAILBOX_AGENTS_ALIKE_NEIGHBOURS` of them
agree, and their category is `none` or one `topic` could choose for this
sender, the dimension takes it with the match `alike`, no quote and no
call of the model. Its details name how many agreed, the lowest
similarity and the id of the nearest mail. Fewer, differing, or a
category `topic` could not choose: `topic` asks as before. Of the mails
it would settle, `MAILBOX_AGENTS_ALIKE_CHECK_PERCENT` go to the model all
the same, chosen by a digest of the message id, and the details record
under `alike` what the earlier decisions said. 100 by default, so at
first it only measures. The examples are the answers of `topic` the check
kept, `none` included, never a category `alike` found itself. Their space
is the dimension's name and a digest of its categories with a topic, so a
change of the topics starts with none and a change elsewhere in the list
keeps them. A refresh takes a category `alike` found as stored, with no
new call, as it takes the model's answer.

**The decision.** The category of the first dimension is the label, as
`report` and the evaluation read it. The category of every later one is a
field under the dimension's name. Each carries its evidence: a quote of
the model is looked up by the check of the runtime, a category found by
code carries none. So a later field whose quote is not found is dropped
alone, and a label whose quote is not found makes the whole decision
refused ([safety](safety.md)). The details of the first dimension stand
under their keys as before, those of a later one under
`<dimension>.<key>`, such as `kind.match`.

**What follows.** When the agent acts, the categories are looked up again
in the list as it is then: by the sender for a category a sender rule
chose, by its name for one the model chose. A dimension whose field the
check dropped, or whose `when` no longer holds, has none. The requests go
to the executor in this order:

1. the keywords of `then`, of every category found, in the order of the
   dimensions,
2. with `mark_done` the agent's own keyword, which says the message was
   decided (section 8).

A category that is held, by `hold`, by `sender_check` for a mail whose
check did not pass, or by the stage of its entry, has its keywords
recorded and not set. The keywords of the other categories are
set all the same. The state keeps which of the three held it
(2026-12-06), and the overview of the [cockpit](cockpit.md) lists the
messages whose keyword waits for the sender check.

## 4. The stage of an entry

An entry of `then` may name a stage. It only lowers what the stage of the
agent allows, it never raises it: below the stage an action needs, the
action is recorded only (decided 2026-11-25). An entry that says
`keyword`, the word of the middle stage before 2026-11-27, is refused
since 2026-12-04, as any other unknown stage.

| Agent | Entry | A keyword |
|---|---|---|
| `full` | none or `suggest` | set |
| `full` | `"stage": "shadow"` | recorded |
| `suggest` | any | set, unless `shadow` |
| `shadow` | any | recorded |

## 5. Mail that arrives in a folder

`"on": {"arrival": "folders"}` takes up a new message in a folder without
a role as well, such as one a rule of the mail server files into, and
`backfill` reads those folders (decided 2026-11-25). Such a message gets
its keywords where it lies. A move by hand sets nothing off: the agent
decides on `message.created` alone, a list with `on.keywords` looks at a
change only for a keyword it waits for (section 8), and a move keeps the
message's id ([mailbox service](mailbox-service.md)). The trash, junk and
spam and the folders below them are never touched.

## 6. The owner's choice

`categorization` moves nothing, so a message the owner moved stays where
the owner put it. A move by hand comes as `message.updated`, which the
agent does not decide on
([categorization](agent-categorization.md#3-what-happens-to-a-message)).
Whether `filing` moves it again, its own concept says
([`filing`](agent-filing.md)).

## 7. Report

`report` names each dimension and, per category, what became of its
mail: keyword set, held, keyword recorded, or only sorted for a category
with no keyword in `then`. A list of groups keeps its heading `groups:`. The
senders in no category of the first dimension are the candidates for the
list, as before. For a dimension with `alike` it says how many categories
earlier decisions found, and of the mails the model decided all the same,
how many it decided as they had (2026-12-05).

## 8. Instances that hand a message on

Several processes of `categorization` may run on one account, each an instance
with a list, a state file, a stage and metrics of its own,
`MAILBOX_AGENTS_INSTANCE` ([configuration](configuration.md)). One hands a
message on to the next by keywords, which a person sees in a mail client
and may correct (decided 2026-11-25). The actor `filing` takes up the
keywords at the end. The example of the live setup,
`containers/live/mailbox-agents/chain/`:

| Process | Waits for | Decides | Sets |
|---|---|---|---|
| `partner`, an instance | the arrival in the inbox | the partner by the sender | `agent-partner-<partner>`, and its sign |
| `bookkeeping`, an instance | the arrival, and `agent-partner-*` | the partner by its keyword, the kind by the recognizer `invoice` | `agent-invoice`, and its sign |
| the actor `filing`, with `filing.example.json` | `agent-categorized-bookkeeping`, the sign of `bookkeeping` | its rules, by the keywords, no model | the move to `Providers/<partner>/Invoices`, and `agent-filed` |

- **Waiting for a keyword.** A list with `on.keywords` is asked about
  `message.updated` too. A message that carries a keyword it waits for is
  decided again, whoever set the keyword, the agent's own keyword on it
  or not, never one in the trash, junk or spam. What code decides is
  worked out anew, so a keyword a person corrected counts. What the
  model answered is taken as stored, with no new call: a dimension the
  model did not answer before stays without a category. The executor
  takes only what is not there yet. Without `on.keywords`, an update is
  left as before.
- **The sign.** `"mark_done": true` sets the agent's keyword after every
  decision, `none` included. An instance's keyword is the agent's with
  `-<instance>` after it, `agent-categorized-bookkeeping`. A later
  process waits for it, so `filing` moves once, after `bookkeeping`
  decided. Without `mark_done` the agent sets no keyword of its own.
- **`shadow` sets no keyword.** An instance others wait for runs in
  `suggest` at least, or the next never starts.
- **No circle.** A list never waits for a keyword it sets itself, and an
  instance does not start when its list waits for its own keyword. Across
  instances the command `check categorization/partner=partner.env
  categorization/bookkeeping=bookkeeping.env`, each with the settings
  file it runs with, names each circle of lists that set each other off,
  with exit code 1. The rules hold for every agent that waits for a
  keyword, and `check` reads several agents together the same way:
  [chains of agents](chains.md). Until 2026-12-04 `check --agent
  categorization` read the lists of instances alone, a second way that
  is gone.
- **The feed.** A keyword set or taken off comes as one
  `message.updated` of the same id, measured through the mailbox service
  at Stalwart ([mailbox service](mailbox-service.md)). One set or taken
  off in a mail client over IMAP comes the same way, measured there too.
- **An account without keywords**, POP3 or an IMAP server that keeps
  none, gets no keyword: the service refuses it with `501
  not_supported`, the runtime logs the refusal and records nothing, the
  message ends and the pass goes on (`tests/runtime/test_runtime_actions.py`
  in the agents' suite). There the chain marks nothing and `filing` has
  nothing to move by. Gmail keeps keywords through the service since
  2026-11-29.

Until 2026-12-03 an instance of `categorization` could move as well, and
the example of the live setup had an instance `filing`. On 2026-11-27 it
was decided to keep both side by side until the actor [filing](agent-filing.md)
had proven itself in `shadow` and Gmail was reached through labels.
The actor ran in `full` on a copy of a real mailbox on 2026-12-02, and
Gmail keeps keywords as labels since 2026-11-29. Since 2026-12-03 the
actor moves alone.

### The recognizer `invoice` in place of `invoices`

The recognizer `invoice` asks the question of the agent `invoices` with
its prompt `v5`, its schema and its rules. `eval --agent categorization
--recognizer invoice` scores it alone in the space of `invoices`, so the
gold set of `invoices` serves unchanged. On the gold set of the test
account, through the same model alias, it reached the numbers of
`invoices` on 2026-11-25
(`reports/mailbox-agents/categorization/2026-11-25-v3-invoice-v5-mail-classifier.json`
beside `reports/mailbox-agents/invoices/2026-11-23-v6-v5-mail-classifier.json`).
`invoices` was to go only after a run in `shadow` on the owner's mailbox
fitted as well (decided 2026-11-25). Both ran in `shadow` on the owner's
mailbox on 2026-11-25, read-only, the recognizer decided as `invoices`
did, and `invoices` was removed the same day. How a list takes its place:
[From invoices](#from-invoices). `live/mailbox-agents/chain.py` runs the
two example instances and the actor `filing` on the test account
([testing](testing.md)).

### From invoices

A mailbox that ran `invoices` takes an instance of `categorization` and
the actor `filing` in its place, after the example lists of
`bookkeeping` and `filing` in `containers/live/mailbox-agents/chain/`:

| `invoices` | in the lists |
|---|---|
| looked at new mail in the inbox | `bookkeeping` with `"on": {"arrival": "inbox"}` |
| looked in the folders of `INVOICES_FOLDERS` | `bookkeeping` with `"on": {"arrival": "folders"}`, or `"keywords"` on the keywords an earlier instance sets per partner |
| asked whether a message is an invoice | a category of `bookkeeping` with `"recognize": "invoice"` and the keyword `agent-invoice` in `then`, and `"mark_done": true` |
| moved an invoice into `INVOICES_SUBFOLDER` below its folder | `filing` with `"on": {"keywords": ["agent-categorized-bookkeeping"]}` and a rule with `below` |
| moved an invoice of the inbox into `INVOICES_INBOX_FOLDER` | `filing` with a rule with `move` to that folder |

The settings `INVOICES_FOLDERS`, `INVOICES_SUBFOLDER` and
`INVOICES_INBOX_FOLDER` are no longer read, and an unknown setting is
left alone. Mail `invoices` marked carries `agent-invoice`: a category
that names that keyword in its `keywords` takes it up as an invoice. The
state file `invoices.db` stays where it is and nothing reads it. Its open
items are not carried over: an invoice that a person moved by hand into a
folder is no longer followed there. A keyword set by hand starts an
instance that waits for it instead. On an IMAP account whose server
keeps no keywords, and on POP3, nothing of it applies.

## 9. Not part of it

- Forwarding a message. A forward as a draft is the action
  `draft_forward` of the [agent contract](agent-contract.md), and its
  send the action `send_forward`, which the actor `forwarding` takes, not
  `categorization` (2026-11-27, the send 2026-12-03).
- A threshold on how sure a recognizer is. The field `confidence` of a
  `Choice` is there and stays empty, until a gold set is large enough to
  measure it.
