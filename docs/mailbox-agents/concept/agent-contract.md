# Concept: the agent contract

Part of the [concept](../CONCEPT.md).

Every agent package defines exactly one concrete `Agent` subclass in its
`agent.py`. A package under `agents/` without `agent.py` is not an agent.
The class attributes are validated on instantiation.

**Two kinds of agent.** An agent is a classifier or an actor, a subclass of `Classifier` or of
`Actor`, both subclasses of `Agent`. The registry refuses an agent that is
neither.

| Kind | What it reads | A model | What it writes |
|---|---|---|---|
| `Classifier` | the message, its text among it | where its limits allow | `baseline`, `decide`, `effect` and the rest of the methods below |
| `Actor` | the message as `Placed` alone | never | the setting and the model of its list, `rule`, `act`, `fate`, and `takes` if it wants |

A classifier reads a message and answers a question about it, with
rules or with the model. `awaiting_reply`, `inquiries`, `summarizing`,
`categorization` and `counting` are classifiers. An actor acts on mail by its keywords,
by a list its owner wrote, with no model and without reading what a
mail says. Actors are agents of their own, not instances of
`categorization` (decided 2026-11-25). `categorization` keeps its
moves until an actor that files mail has proven itself in `shadow`:
until then there are two ways to the same move (decided 2026-11-27).
The second condition of that decision, Gmail reached through labels,
counts as met since the service keeps keywords on Gmail as labels
(2026-11-29). Since 2026-12-03 `categorization` moves no mail: it sets
keywords, and the actor `filing` moves mail by them
([filing](agent-filing.md)).

An actor sees a message as `Placed`:

| `Placed` shows | |
|---|---|
| `ref` | the ids of account and message |
| `folders` | its folders by path and role, `in_inbox`, `own_folder` |
| `keywords` | the keywords it carries |
| `sender_check` | what the receiving server stated about the domain of its sender: `pass`, `fail` or `unknown` |
| `sent_by(addresses)` | whether it came from one of `addresses`, yes or no. The address itself is out of `repr` and of a comparison |

Never its subject, text, sender or the names of its attachments. The
code keeps this narrow view, not a right of the mailbox service: the
service has no right to read the metadata of a mail alone.

The base `Actor` puts the methods of `Agent` together from `rule` and
`act`. `admit` takes a message that carries a keyword `waiting`
names, lies in none of the trash, junk, spam, drafts or sent mail, and
that `takes` takes. `baseline` and `decide` answer `rule`, `effect`
answers `act`, and `refresh` works the rule out anew. As for every
agent that waits for keywords, a new message and an update are
observed, and `decide_again` takes up one that carries a waited keyword
and that `admit` takes, so an actor keeps no row of a message it does
not take (2026-12-04). `backfill` reaches mail that carries one. A decision is labelled `rule-<n>` by the place
of its rule, from 1, or `none`, and the version of its list is a
digest of it (`list_version`), so a changed list is new work. The
contract refuses an actor whose limits allow a model call, and one
that writes one of the methods the base puts together.

**The list of an actor (2026-12-04).** An actor names the setting of
its list (`list_setting`) and its model (`list_model`). The base reads
the list once, with `prepare`, from `contract/lists.py`: `On` for what
it waits for, a rule of `ListRule` with the keywords a message carries,
or of `CheckedRule` with `sender_check` as well, a `RuleList` with
`waiting`, `waits_for` and `first`, and one loader, `load_list`, whose
message names the place of a rule, never its text. Each actor keeps its
own rules, their fields and their bounds. From the list the base says
`waiting`, `prompt_version` and `checks_senders`, which is true where a
rule waits for a passed check. `carries_own` serves `takes`, and
`summarize` counts per rule what `fate` says of each message, in the
order of `fates`. `Placed.held` holds the rule of the sender check that
`forwarding` and `handover` share: a failed check holds a rule back,
and one that did not pass where the rule asks for a passed one.
`categorization` keeps its own: a category with the switch off does not
look at the check at all.

| Attribute | Meaning |
|---|---|
| `name`, `version`, `description` | identity. `name` equals the package name |
| `triggers` | the feed events it wants, each with its route, `decide` or `observe`, and whether it wants the tick |
| `actions` | the actions it may take, from the list below |
| `limits` | model calls per message and per day, none by default, so an agent that asks a model names both (2026-12-04), the longest quote or value an answer may hold, 300 characters, the forwards it may draft per day, none by default, the messages it may hand to other agents per day, none by default (2026-12-03), and the texts it may have embedded per day, none by default (2026-12-05) |
| `requires` | the settings that must be present before it starts, as a tuple of their field names. None by default |
| `default_keyword` | the keyword it sets when `MAILBOX_AGENTS_KEYWORD` is unset |
| `prompt_version` | the version of the prompt its model step runs under. A class names a fixed one, an agent whose decision rests on a list or a setting works it out whenever it is read: `categorization` and an actor from its list, `summarizing` from its settings (2026-12-04). None by default |
| `report_labels`, `report_fields` | the labels and field names an evaluation report names in plain text, its own fixed ones. Any other, such as the name of a group of `categorization`, becomes `label-<n>` or `field-<n>` there (decided 2026-11-19). None by default |
| `decides_alone` | that it decides a message alone: its decision on one message reads and writes nothing a decision on another message uses, no thread and no open item. Only then may the loop decide several of its messages at once (`MAILBOX_AGENTS_MODEL_CALLS_AT_ONCE`, [runtime](runtime.md)). The examples of earlier decisions alike are left out of it: messages decided at once do not see each other's examples, so a result may differ from one decided alone. An agent that asks no model may not declare it. `categorization` and `inquiries` do (2026-12-05). False by default |
| `wants_owner` | the labels of a decision that ask something of the owner. A page for the owner, such as the cockpit's, gathers the decisions with one of them and names no agent. Only a classifier declares them. `summarizing` declares `asks` (2026-12-06). None by default |
| `due_field` | the field of such a decision that says by when it is wanted, as the mail says it, so a page can put the nearest first. Only beside `wants_owner`. `summarizing` declares `deadline` (2026-12-06). None by default |
| `exemplars` | what of its decisions a later mail may be compared with: `of(decision)` names the values the model chose and the check kept, each as an `Exemplar` with the space it was asked for neighbours in, such as a dimension of a list. The runtime keeps each as an example with the vector of the text it embedded for that space in the same attempt. `spaces()` names the spaces it has now and `text(message, space)` the text it embeds for a message in one, so `examples rebuild` embeds the examples anew under another embedding model. None by default, and an agent that names none keeps none (2026-12-05) |

**Marked mail a state file does not know.** From 2026-11-19 an agent
could declare `skip_marked` to leave alone a message that carried its
keyword while its state file held no step for it. The switch was taken
out on 2026-12-04, as no agent used it. An agent leaves its marked mail
alone by a rule of its own: `categorization` refuses in `admit` every
message in the inbox that carries its keyword, and an actor refuses in
`takes` every message that carries its own.

**An agent's keyword is `agent-<word>` (decided 2026-11-18).** A keyword
in that form is recognisable as set by an agent, shares no name with a
keyword another mail client or tool uses, and carries no `$` in front, as
IMAP registers such keywords with meanings, `$Junk` for a spam filter,
`$label1` for a tag of Thunderbird. It is lower case, as a service may
answer keywords in lower case. The contract refuses a `default_keyword`
that is not lower case letters, digits and dashes, the same form
`MAILBOX_AGENTS_KEYWORD` must have (2026-11-20). The defaults:

| Agent | Keyword |
|---|---|
| `awaiting_reply` | `agent-awaiting-reply` |
| `inquiries` | `agent-inquiry` |
| `summarizing` | `agent-summarized`, set after every decision |
| `categorization` | `agent-categorized` |
| `counting` | `agent-counted`, never set |
| `filing` | `agent-filed` |
| `forwarding` | `agent-forwarded`, set once the outbox took a forward of the message |
| `handover` | `agent-handed-over`, set once another agent accepted the message |

`MAILBOX_AGENTS_KEYWORD` names another keyword for one deployment.

| Method | Meaning |
|---|---|
| `select(event)` | whether this event concerns the agent, and its route: `decide` or `observe`. Code only. By default, for an agent that waits for keywords, `observe` for `message.updated`, and for `message.created` too unless `takes_arrivals()` says yes, then `decide`. Otherwise the route its `triggers` name for the type of the event (2026-12-04) |
| `listens(event_type)` | whether the agent is shown events of this type at all: those its `triggers` name, and while it waits for keywords `message.created` and `message.updated`. The loop asks it before `select` (2026-12-04) |
| `takes_arrivals()` | for an agent that waits for keywords: whether it also decides a new message as it arrives, without one, as `categorization` with `on.arrival` does. No by default (2026-12-04) |
| `admit(message)` | after the fetch, whether the message is one for the agent, such as one in the inbox. Code only |
| `baseline(message)` | the question answered by rules |
| `decide(message, context)` | the question answered with the model, within the limits |
| `effect(decision, message, context)` | the actions that follow from a decision |
| `observe(message, context)` | for an event routed to `observe`: the actions it calls for, no model |
| `tick(now, context)` | for agents with deadlines: what is due |
| `prepare()` | reads what the agent needs beyond its settings, such as a list in a file |
| `waiting()` | the keywords the agent waits for, as patterns, as a list that hands over by keywords names them: a keyword, or the start of one with `*` at its end. Code only. None by default. `check` reads them across agents (2026-12-03) |
| `waits_for(keyword)` | whether the agent waits for a keyword, case aside: one of `waiting()`. An agent that waits for its own keyword would set itself off: `status` names it, and it does not start (2026-11-27) |
| `asks_model()` | whether the agent, as configured, asks a model and needs the gateway. Asked after `prepare()`. By default whether its limits allow a call. `categorization` asks one only when a recognizer of its list does: a category with a topic, or one that names the recognizer `invoice` (2026-11-25) |
| `backfill_folder(folder)` | whether `backfill` takes up the messages of this folder besides the inbox and sent mail. No folder by default |
| `keywords()` | the keywords the runtime may set and take off for it: its own, and those its configuration names, such as the keywords of the list of `categorization` (decided 2026-11-25). Code only, never from an answer of the model. Its own by default |
| `recipients()` | the addresses the runtime may draft a forward to for it, in lower case: from its configuration, never from a mail or an answer of the model. None by default (2026-11-27) |
| `sends_to()` | the addresses the runtime may send a forward to for it, in lower case, each one `recipients()` names: from its configuration only. None by default, and an agent that names none sends nothing (2026-12-03) |
| `checks_senders()` | whether a part of what it does, other than a send, waits for a passed sender check, such as a group of `categorization` with `"sender_check": "required"` or a rule of an actor that asks for a passed check: `status` then names each account that checks no sender. From its configuration only. False by default (2026-12-03) |
| `hands_over()` | for each rule that hands a message to another agent: the keywords it is for, the id of that agent at the gateway, the labels of the agents whose results go along, such as `summarizing` or `categorization/bookkeeping`, and what of the mail goes along beyond them (`include`). From its configuration only, never from a mail. `check` says when a rule sends a result without waiting for a keyword of its agent. None by default, and an agent that names none hands on nothing (2026-12-03) |
| `may_create(path, folders)` | whether the runtime may make the folder at `path` for it: one its configuration names. `folders` are the account's folders by path, so an answer may rest on the folder above and its role. Code only, no folder by default |
| `decide_again(message)` | after `observe`: whether the message is decided again, taken up anew as `backfill` does. Code only. By default one that carries a keyword the agent waits for and that `admit` takes now (2026-12-04) |
| `refresh(stored, message)` | a decision stored before, as it holds for the message now: what code decides may be worked out anew, never what the model answered. The runtime asks it before it reuses a stored decision. Unchanged by default (2026-11-25) |
| `alone(part)` | for `eval --recognizer`: one part of the agent as an agent of its own, scored alone in its own space, such as the recognizer `invoice` of `categorization`. None by default (2026-11-25) |
| `trace_parts(decision)` | the parts of a decision a span names below the span of the decision, such as the dimensions of `categorization`: a kind and attributes that are ids, states, counts or codes, never anything of the mail or the owner's text. None by default (2026-11-25) |
| `summarize(shown)` | for `report`: lines about the messages shown, each given as sender, decision and its actions with whether each was carried out |

An event routed to `decide` makes the message `pending` and runs the steps
of [runtime](runtime.md) once per message, prompt version and model. An
event routed to `observe` is one that may come many times for one message,
such as an update of its flags. It is fetched and handed to `observe` at
once.

The `context` is all an agent reaches while it works: the model, as one call
with a schema that the runtime counts, records and keeps the content of for
the evidence check, the mailbox read-only, its open items, and `now`, the
clock of the runtime, and `alike`, the earlier decisions alike (2026-12-05).
`alike.neighbours(space, text, least=..., thread_id=...)` answers the
examples of a space whose text is at least `least` alike, nearest first,
each a `Neighbour` with the id of its message, its value and its
similarity. `alike.terms` names the settings for it: the threshold, how
many must agree and the share the model decides all the same. The
message itself and the mails of its thread are left out,
as a reply quotes the mail before it. One text is embedded once per
attempt, however often it is asked for, and none past the limit of the
day. Where nothing is wired, as in `eval`, for `observe` and for the tick,
it answers none and calls nothing. The items are opened, started again, read, by
message, by thread or when due, closed with a reason, and found closed
with their keyword still counted as set (`marked_closed`, 2026-11-20). Its settings an agent has as `self.settings`, not in
the context (2026-11-19). An agent never holds the mailbox client, the
gateway client or the state file.

The actions that exist:

| Action | Reversible by |
|---|---|
| `add_keyword` | `remove_keyword` |
| `remove_keyword` | `add_keyword` |
| `move_to_folder` | a move back, the previous folder is recorded |
| `create_folder` | none by an agent: deleting a folder needs a right no agent has. The owner removes an empty one |
| `draft_forward` | none by an agent: the draft lies in the owner's drafts folder, where the owner deletes it. It changes no message and sends nothing |
| `send_forward` | none by anyone: the forward has left the mailbox. It sends the draft `draft_forward` made for the message, and no other |
| `hand_over` | none by anyone: the message has gone to another agent. It names the message, never a quote of it (2026-12-03) |

An agent declares which of them it uses, and the runtime carries out no
other. A new action is added here first, with how it is taken back,
and in the runtime as a module of its own with one record in the table
of the executor ([runtime](runtime.md)). A
classifier declares neither `draft_forward`, `send_forward` nor
`hand_over`: what it reads may hold what a forward or a message to
another agent would carry away.

**A forward as a draft (decided 2026-11-27).** `draft_forward` puts a
forward of a message into the drafts folder of its account, to the
addresses the agent names, and sends nothing. It has no way back by an
agent, as `create_folder` has none, and is accepted for the same
reason: it changes no message. The runtime takes it only on these
terms: it is declared, the account is one the agent works on, every
address is one that `recipients()` of the agent names, from its
configuration and never from a mail or an answer of a model, the form
is `inline` or `attachment`, the message lies in none of the trash,
junk, spam, drafts or sent mail, there is no forward drafted for it
yet, and no more drafts were made today than `limits` allows. The
stages `suggest` and `full` take it. The id of the draft is kept with
the action.

**A forward sent (decided 2026-12-03).** `send_forward` hands the draft
of a forward to the outbox of the mailbox service, which sends it in the
background, tries again while the provider is away and never sends it
twice. It has no way back by anyone. The runtime takes it only in `full`
and only on these terms: it is declared, the account is one the agent
works on, every address is one that `sends_to()` of the agent names,
the form is `inline` or `attachment`, and what is sent is the draft the
agent made for the message in `full`, by the id kept with it. A draft
made in `suggest`, one the state does not know, or one found among the
drafts after its answer did not come, is the owner's: its
send is not taken and is no failure (`actions.not_sent`). A send is
taken once per message. Its request carries a key made of the agent,
the account and the draft, so a send whose answer did not come is asked
again with it within 24 hours and answered with the same job, and is
never asked after them: it then ends as `unknown` for the owner to look
at (`actions.send_ended`). After a send the runtime follows its job: each
pass reads the jobs of at most 20 open sends, the oldest first, and keeps
the end the outbox names with the send, `sent` (`actions.sent`) or
`failed`, `unknown` or `cancelled`, and `gone` for a job the service no
longer knows (`actions.send_ended`). A service away ends that step for
the pass, without a word. Before every pass and every backfill of an
agent that sends, in `full`, the runtime reads the user's grants from the
service and ends the command with exit code 2 when one that allows
sending names no recipients, a pattern, an address the agent does not
send to, or no number a day, when an address the agent sends to is in no
grant, when a right a send needs is missing, or when the account keeps
no drafts or keywords. An account of `ACCOUNTS` the user is not granted
at all for the moment is not judged: it counts as away, and the agent
goes on with the others (2026-12-23). An account that checks no sender is
said once,
with the hint to its `authserv_id`: no mail of it passes, so none is
sent.

**A message handed to another agent (2026-12-03).** `hand_over` sends
another agent a message over A2A, through the gateway: the ids of the
mail, the keywords that made the agent hand it on, and the results of
the agents its configuration names, read from their state, and beyond
them the text of the mail and links to its attachments where a rule
names them (`include`). It has no way back by anyone. The runtime builds the message itself, so the agent
that asks for it sees no more of the mail than before. It takes it only
in `full` and only on these terms: it is declared, the account is one
the agent works on, the target is one a rule of `hands_over()` names,
every result and every part of the mail it includes is one such a
rule names for it, every keyword it names is one
the message carries, the message lies in none of the trash, junk, spam,
drafts or sent mail, and no more messages were handed on today than
`limits` allows. It is taken once per message and target. What it
holds, how an answer counts and how a call without one is asked again:
[agent-handover.md](agent-handover.md).

The runtime carries out an action only on these terms: it is declared, a
keyword is one the agent names in `keywords()`, its own or one its
configuration names (2026-11-25), a move goes into a folder that exists and is
neither the trash, junk or spam nor below them, the message itself is in
none of them nor in a folder below one, and the account is one the agent
works on. A message in one of them is the owner's choice: its action is
logged as refused and not counted as a failure, and the runtime notes it
so an item of it is not asked about again. The path of a folder, for a move or to be made, is names between
slashes: one that starts or ends with a slash, holds two in a row or names
`.` or `..` is refused, whatever the agent may make. A folder is made only when the agent's `may_create` answers yes
for its path, the folder above it exists and is none of those three nor
below them, and no folder of the same name exists in another case. A folder
below a missing one is made after it, each as an action of its own,
recorded under the message whose move needs it. Before the folders and the
move of a message, the runtime reads the account's folders anew, so a
folder the owner deleted or renamed since the last look is made again, not
taken as there. One deleted between that look and the write refuses the
folder or the move, and the message stays where it is, not ended as gone.
`create_folder` is the one action without a reverse of its own. It is
accepted because it changes no message (decided 2026-11-18). An action
whose result is already there is not taken again. A write whose answer does
not come, a timeout or a service away, is looked up at once: an action
whose result is there counts as taken, so a move that went through counts
as the agent's one move, and one whose result is not there is dropped. When
the service cannot tell either, it stays recorded and not taken. What the
stage does not allow is recorded as what would have been done, and so is an
action the agent asks to be `held`, whatever the stage: for a group of
[categorization](agent-categorization.md) whose keyword would lend a forged mail trust,
and for a rule of an actor whose sender check the mail did not pass.
An action recorded and not taken is recorded once per message and stage:
asked for again with the same argument, as by a second `backfill`, it adds
no row and no log line, and counts as recorded (decided 2026-11-18). A
folder recorded and not made counts as there for the folder and the move
below it in the same effect, and they are recorded only too, whatever the
stage: a stage that records only, or a folder held, records the folders and
the move alike, and never sends a move into a folder that is not there.

**A message is moved at most once by one agent (decided 2026-11-18).** A
move of a message the agent has moved before is not taken, so a message the
owner moved back, into the inbox or anywhere, stays where the owner put it,
also when `backfill` takes it up anew. It is a settled state, not a
refusal: the line `actions.kept` says so at INFO, no failure is counted,
however often an update asks for the move again (2026-11-19). The folders
the move would need are not made either, so no empty folder is left behind
it. A move only recorded in `shadow` or `suggest` does not count. A message
moved by hand never wanders back in a later pass. The actions of one
message are taken in order, and after a refused move, folder or send, or
a move or send not taken, the rest are not taken.
After a move, folder or send recorded only, by the stage or held, the
rest are recorded only, as if held, whatever the stage allows (decided
2026-11-18, the send 2026-12-03). So a keyword that says a message was
moved or sent never stands without the move or the send,
and the rule lives in the runtime alone: an agent asks for its actions
whatever the stage and compares no stage. A draft of a forward and a
hand-over stop the rest in the same way. This holds for an effect, for
`observe` and for the tick alike: the tick's actions are taken message by
message.

`status` reports for each agent whether it is ready and which required
setting is missing, without starting it. The settings of the gateway are
required of an agent whose `asks_model()` says so once it is prepared,
its address and key also of an agent whose `hands_over()` names a rule,
and an agent that cannot be prepared yet, as a setting of its own is
missing, is not asked.
