# Concept: the agent `summarizing`

Part of the [concept](../CONCEPT.md).

**Question:** what does this mail say, and does it ask something of the
owner?

| | |
|---|---|
| Triggers | `message.created` in the inbox. With `SUMMARIZING_KEYWORDS` instead a mail given one of those keywords, on `message.created` and `message.updated` |
| Baseline | the label by rules: a question mark at the end of a word, a phrase of a request in German or English, or a date after "bis", "by" or "until". No field |
| Model | label `asks` or `informs` with its quote, then the fields of the form the settings name |
| Actions | `add_keyword` |

A classifier ([agent contract](agent-contract.md)), built on 2026-12-03.
It writes nothing into the mailbox but its keyword: no draft, no mail.
What it found is read in the [cockpit](cockpit.md): the fields of a row
on the page of the instance, the card with its quotes on the page of a
message. `report` counts per label how many messages, and how many with
a field kept. Handing a summary on
to another agent is the work of the actor
[`handover`](agent-handover.md), built since 2026-12-03: a rule that
names `summarizing` in its `results` sends the card with the mail to
another agent, so it leaves the account. Asked over A2A,
`summarizing` itself tells a peer no more than any agent does: the
label and whether its quote was found, its fields only where the owner
set `A2A_FIELDS` ([peers over A2A](a2a.md)).

## The label

`asks` when the mail wants the owner to do something: to answer, to
decide, to confirm, to pay, to deliver or to come. `informs` otherwise.
The label comes with a quote the evidence check finds in the mail. A
label whose quote is not found is recorded and not acted on
([safety](safety.md)). The agent declares `asks` as the label that wants
the owner and `deadline` as the field that says by when
([agent contract](agent-contract.md), 2026-12-06).

## The forms

`MAILBOX_AGENTS_SUMMARIZING_FORM` names what the model writes, each with
a prompt of its own in `prompts/<form>.v1.md`:

| Form | Fields, each null when the mail does not say it |
|---|---|
| `card` (default) | `gist`, what the mail says in one sentence. `request`, what the sender wants the owner to do, null for `informs`. `deadline`, the date or time by which. `amount`, a sum of money with its currency. Each a value and its quote |
| `quotes` | `passage_1` to `passage_3`, passages of the mail copied as they stand, each its own quote. Nothing the model wrote is kept |
| `text` | `text`, a paragraph of a few sentences, with the passage it mainly rests on as its quote, and `passage_2` and `passage_3`, up to two more passages it rests on, each its own quote |

Every value comes with a quote the evidence check looks up in the mail.
A field whose quote is not found is dropped, and its evidence stays in
the state marked not found. The quote proves the passage, not the
paraphrase: a gist beside a found quote says that the passage is there,
not that the sentence tells it right. Whether a gist is right stays a
person's reading, and the cockpit shows the value and its quote side by
side.

A paragraph of the form `text` whose main passage is not found is
dropped like any field, and its other passages stay or go each by its
own quote. The passages prove that the mail says them, not that the
paragraph tells the mail right or leaves nothing out: a paragraph says
more than its passages, so it is the form to read with the most care.

A value or quote holds at most 300 characters, a whole answer at most
2000, as for [inquiries](agent-inquiries.md). The paragraph of the form
`text` alone may hold 600: the agent's `answer_text` is 600, and the
schema holds every other value and quote to 300. The schema of each form
stays within the 16 parameters with a union type the Claude API compiles.

## The unit

`MAILBOX_AGENTS_SUMMARIZING_UNIT` names what the model is given:

| Unit | What the model is given |
|---|---|
| `message` (default) | the sender, the subject and the first 8000 characters of the text of one mail, the name and the subject cut at 300 characters, the address at 320, as `inquiries` cuts them |
| `thread` | the same of the mail, and before it the earlier mails of its thread, oldest first, each with its sender and subject. The mail takes its 8000 characters first. The earlier mails take what is left, from the newest back, each cut to the room left, at most ten mails in all. A mail without a thread, or the first of one, is given alone |

The evidence check looks a quote up in every mail given, in the same cut
text. The card belongs to the mail the agent took up, read in the light
of the earlier ones, and the prompt says so: no extra call, each mail of
a thread gets its card when it arrives. The service answers a thread
without the text of its mails, so each earlier mail is read on its own,
and only while room is left: a long thread costs up to nine reads of the
service beside the one of the mail. A mail of the thread gone since,
or one without text, is left out.

Which mail is earlier follows the order of the service: by the time a
mail was received, else its date. Among mails received at once the date
decides, which the service leaves in the order they came. Mail put into
a mailbox together, as a copy or an import, shares its received time:
the live check found the reply of the invented mail before the mail it
answers, both received in the same second (measured 2026-12-03). The
service lists the newest mails of a long thread: a mail older than those
is given alone, never with later ones (2026-12-23).

## Which mail

Without `SUMMARIZING_KEYWORDS` every new mail of the inbox. With it only
a mail that carries one of those keywords, given by an earlier agent of a
chain or by a person, wherever it lies, but none in the trash, junk,
spam, drafts or sent mail. The keywords are written as the `on` of a
list: a keyword, or the start of one with `*` at its end, compared
without case. An agent that waits for its own keyword does not start.

A text shorter than `SUMMARIZING_MIN_CHARACTERS`, 600 by default, is its
own summary: the baseline labels it and no model is asked. With the unit
`thread` too the text of the mail alone counts.

## The keyword

Every decision the evidence check let through gets the keyword
`agent-summarized`, `asks` and `informs` alike, in `suggest` and `full`.
With an instance it is `agent-summarized-<instance>`. A later part of a
chain waits for it. `shadow` records the decision and sets nothing. The
keyword says that a summary is there, not what it says: no actor acts on
the label or on a field.

## The settings

| Setting | What it does |
|---|---|
| `SUMMARIZING_FORM` | `card`, `quotes` or `text`, `card` when unset |
| `SUMMARIZING_UNIT` | `message` or `thread`, `message` when unset |
| `SUMMARIZING_LANGUAGE` | the language a value of the card or the paragraph is written in, such as `German`, letters, spaces and dashes, at most 40. Empty: the language of the mail |
| `SUMMARIZING_MIN_CHARACTERS` | the shortest text a model is asked about, 600 when unset |
| `SUMMARIZING_KEYWORDS` | the keywords it waits for, comma separated, `*` at the end for every keyword a pattern starts. Empty: every new mail of the inbox |

The version a decision is stored under is the prompt's, the form and
the unit, `v1-card-message`, with the language after it when one is set,
such as `v1-card-message-german`. A change of any of them is new work for
mail decided before, as a changed list is for `categorization`.

## What is stored

The decision with its fields and their quotes, as long as the state is
kept, as for `inquiries`. The state then holds a short version of every
mail the agent summarized, and the quotes it rests on.

## How it is measured

The label, `deadline` and `amount` against a gold set of labelled mail
([evaluation](evaluation.md)). `gist`, `request` and the passages are
free text, which no gold line names: the report counts for each how often
its quote was found and how often the evidence check dropped it. The
invented mail of the live setup carries labels for `summarizing` where
the answer is plain, and `live/mailbox-agents/gold.py` writes them as
`gold-summarizing.jsonl`. Most of that mail is shorter than 600
characters, so a run that measures the model sets
`SUMMARIZING_MIN_CHARACTERS` to 0.

Measured on 2026-12-03 on the 16 labelled mails of the live setup, with
the model behind its gateway and `SUMMARIZING_MIN_CHARACTERS` 0: every
label right in both forms, the rules alone 15 of 16. The evidence check
dropped no quote. One deadline counted wrong, written another way than
its gold line. The reports are in `reports/mailbox-agents/summarizing/`.

## Risks

A hidden instruction in a mail can at worst make a misleading sentence
beside its quote in the cockpit, or, where a rule of `handover` names
`summarizing`, a misleading text in the agent the card is handed to. No
code of the agents acts on a value of the card or on a passage.
