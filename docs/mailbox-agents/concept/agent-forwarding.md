# Concept: the agent `forwarding`

Part of the [concept](../CONCEPT.md).

An actor ([agent contract](agent-contract.md)): it drafts a forward of
mail with certain keywords, by a list its owner wrote, and sends it where
a rule asks for it. Without such a rule it sends nothing: the forward
lies in the drafts folder of the account until the owner sends or
deletes it. It asks no model and reads nothing of what a mail says. It
sees a message as `Placed`: where it lies, the keywords it carries, its
sender check, and whether it came from an address of a rule. Built on
2026-11-27, the send on 2026-12-03.

## Its question

Which rule of its list fits the keywords of this message, and may its
forward be drafted and sent?

## The list

`MAILBOX_AGENTS_FORWARDING_FILE` names a JSON file, as
`config/benethos-mailbox-agents/forwarding.example.json` shows:

```json
{
  "on": {"keywords": ["agent-invoice"]},
  "rules": [
    {"keywords": ["agent-invoice"], "to": ["books@example.org"],
     "forward_as": "attachment", "sender_check": "required"}
  ]
}
```

| Field | What it holds | Form |
|---|---|---|
| `on.keywords` | the keywords the list waits for, a `*` at the end for every keyword it starts. Without `on`, every keyword of its rules | lower case letters, digits and dashes, 1 to 50 |
| `rules` | the rules in order, the first that fits holds | 1 to 50 |
| `keywords` of a rule | the keywords a message carries, all of them | lower case letters, digits and dashes, 1 to 10 |
| `to` | the addresses of the forward | 1 to 5, each one `@` between two parts, no white space, at most 254 characters, compared in lower case, one named twice kept once |
| `forward_as` | `inline`, the message quoted with its attachments, or `attachment`, the message as a file | `inline` when left out |
| `sender_check` | `required`: a draft only when the sender check of the message passed, `off`: also when it is `unknown` | `required` when left out |
| `send` | `true`: the draft is sent in `full` when the sender check passed (2026-12-03) | a boolean, `false` when left out |

The addresses stand in this list alone: no second list in the settings
names them, and the runtime drafts to no address but those of the list
(`recipients()`) and sends to none but those of its rules with `send`
(`sends_to()`). A message about a refused list names the place of a rule,
never an address or a keyword: both are the owner's own text.

## What it does

The first rule whose keywords the message carries all gives the
addresses and the form. The forward carries no text of its own, the
mailbox service sets its subject.

- **The sender check (decided 2026-11-27).** A message whose check is
  `fail` is never forwarded: the draft is recorded only. One whose check
  is `unknown` is recorded only, unless the rule says `"sender_check":
  "off"`. One that passed is drafted.
- **A send needs a check that passed (decided 2026-12-03).** For a rule
  with `send`, a message whose check passed gets the draft, its send and
  the keyword `agent-forwarded`, in that order. One whose check is
  `unknown` with `"sender_check": "off"` gets the draft alone, never the
  send. One whose check failed, or did not pass where the rule requires
  it, gets the draft and the send recorded only. The check is of the mail
  that came in: whether it comes from the domain its From names. A
  forward sent cannot be taken back, and the keyword that set it off may
  rest on a sender rule, which a forged From meets.
- **Never back to its sender.** A message that came from an address of
  the rule gets no draft: it would go round in a loop.
- **Never the owner's own mail,** nor mail in the trash, junk or spam: a
  message in the drafts or sent mail, or one the owner discarded, is left
  alone, and so is one that carries `agent-forwarded`. A message is taken
  up once it carries a keyword the list waits for, and one without leaves
  no row in the state file (2026-12-04).

A decision is labelled `rule-<n>` by the place of the rule, or `none`.
Its details say why with a code, `send`, `forward`, `sender-check` or
`from-recipient`, never an address.

## By stage

| Stage | The forward | A rule with `send` |
|---|---|---|
| `shadow` | recorded | the draft, the send and the keyword recorded |
| `suggest` | drafted | drafted, the send and the keyword recorded |
| `full` | drafted | drafted, sent through the outbox, `agent-forwarded` set on the message (2026-12-03) |

The agent asks for its actions whatever the stage. The runtime takes each
as the stage allows ([agent contract](agent-contract.md)): it sends only
in `full`, and only the draft it made for the message in `full`. A draft
of `suggest` is the owner's and is not sent later.

## Its limits

- **Once per message.** The state file holds that a forward was drafted
  or sent, and neither is done again, whatever update comes. Once the
  outbox took a send, the keyword `agent-forwarded` lies on the message,
  also when the job ends `failed`, `cancelled` or `gone` later, so a
  state file made anew does not send it again either: a `backfill` skips
  it. Mail without a send carries no keyword, so a state file made anew
  drafts a second forward for it. With the same state file, a keyword
  taken off sends nothing, and the agent sets it again. A mail is sent
  again only with the keyword taken off and a state file made anew.
- **At most 20 a day.** Every forward is a draft first, so the drafts of
  the day count, sent or not. Beyond them the action is refused and
  logged, and the message ends. A forward only recorded, in a stage below
  `suggest` or held by its sender check, is recorded past them as well.
  The grant in the service has a number a day of its own: a send past it
  waits in the outbox, for up to 48 hours, and then stays as a draft.
- **A forward drafted whose answer did not come** is looked up among the
  drafts: when it is there, it counts as drafted. The draft found may be
  one the owner wrote, so its id is not kept and it is not sent: it stays
  in the drafts for the owner. **A send whose answer
  did not come** is asked again with the same key within 24 hours, which
  answers the same job, and after them ends as `unknown` without the
  keyword.

## Rights

A user of its own in the mailbox service with `mail.read` and `drafts`
on the accounts it works on, and nothing else for a list without `send`
([mailbox service](mailbox-service.md)). For a list with `send`, beside
them the single rights `update_message` for the keyword, and in a grant
of their own the single rights `send_draft` and `list_outbox`, with
`recipients` exactly the addresses of the rules that send and
`max_sends_per_day`. Not the groups `send` and `mail.write`: they hold
more than it needs. It needs no gateway and no key.

## Setting it up to send

- **The grant.** In the UI of the mailbox service, the user of the agent
  gets the grant above. The agent refuses to start in `full` when a grant
  that allows sending names no recipients, a pattern, an address no rule
  sends to, or no number a day, when an address of a rule is in no
  grant, or when a right is missing: `status` says what is missing.
- **The sender check.** An account of IMAP, POP3 or JMAP checks a sender
  only once its setting `authserv_id` names the receiving servers whose
  results it takes, such as `.example.org` for every host below that
  domain. Without it every check is `unknown`, and nothing is ever sent.
  Measured on 2026-12-02 on a copy of real mail: without it 365 of 365
  messages were `unknown`, with it 68 of 69 in the inbox passed. The
  start and `status` say when an account checks no sender. `status` says
  it for a list whose rules only draft as well, where a rule waits for a
  passed check, as such a rule then only records (2026-12-04).
- **The order of a backfill.** `filing` moves mail out of the inbox and
  sent mail, the folders a `backfill` of `forwarding` looks in. When both
  take up the mail of past days, `forwarding` runs first. Agents that run
  on the feed take each message as it comes, whatever the order.

## An account without drafts

An account without a drafts folder, and one of a provider without drafts,
answers `501 not_supported`. The action is refused and logged, the
message ends, and the pass goes on.
