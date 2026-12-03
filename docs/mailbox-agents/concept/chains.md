# Concept: chains of agents

Part of the [concept](../CONCEPT.md).

Agents hand a message on to each other by keywords, which a person sees
in a mail client and may correct (decided 2026-11-25). An agent that
waits for a keyword takes up a message once it carries one. Instances of
[categorization](categorization-chain.md#8-instances-that-hand-a-message-on)
did so first. The rules below hold for every agent that takes part.

## Which agents start by a keyword

| Agent | Waits for | Its sign |
|---|---|---|
| `categorization` | `on.keywords` of its list, beside the arrival or alone | its keyword after every decision with `"mark_done": true`, `agent-categorized-<instance>` for an instance |
| `filing` | `on.keywords` of its list, or without `on` the keywords of its rules | `agent-filed` after a move |
| `forwarding` | `on.keywords` of its list, or without `on` the keywords of its rules | `agent-forwarded` after a send |
| `summarizing` | `SUMMARIZING_KEYWORDS`, every new mail of the inbox when unset | `agent-summarized` after every decision |
| `handover` | `on.keywords` of its list, or without `on` the keywords of its rules | `agent-handed-over` once another agent accepted the message |

A keyword it waits for is written in full, or as the start of one with
`*` at its end for every keyword it starts, compared without case. The
agents `inquiries`, `awaiting_reply` and `counting`, built before, start
by no keyword. A later agent may wait for theirs.

## The rules

- **Start by a keyword.** An agent waits only for keywords its
  configuration names. A message that carries one is taken up, whoever
  set it: an agent, a person or a program.
- **A sign at the end.** An agent that others wait for sets a keyword of
  its own once it has acted, so the next one starts after it, not
  before.
- **`shadow` sets no keyword.** An agent others wait for runs in
  `suggest` at least, or the next never starts.
- **No circle.** An agent never waits for its own keyword: `status` says
  so and it does not start. Across agents `check` names each circle,
  agents that set each other off, with exit code 1:

  ```
  benethos-mailbox-agents check categorization/partner=partner.env \
      categorization/bookkeeping=bookkeeping.env filing=filing.env \
      summarizing=summarizing.env
  ```

  Each item names an agent, an instance after a slash where it runs as
  one, and the settings file it runs with. `check` reads what every agent
  says of itself: the keywords it may set and those it waits for. It
  needs no code per agent. A keyword one of them waits for and none of
  them sets is a note, not a problem: a person may set it by hand. The
  keywords an agent may set include its own, also where it sets it only
  with `mark_done`, so `check` may name a circle that never closes, never
  miss one that does. `check --agent categorization` reads the lists of
  instances of one agent alone, as before (2026-11-25).
- **A result after its sign.** A rule of `handover` that sends the
  result of an agent waits for a keyword that agent sets, so the result
  is there when the message goes. `check` names a rule that does not,
  for an agent named among the others, as a note (2026-12-03).

## The example of the live setup

`containers/live/mailbox-agents/chain/` holds a chain of four:

| Process | Waits for | Sets |
|---|---|---|
| `categorization/partner` | the arrival in the inbox | `agent-partner-<partner>`, and its sign |
| `categorization/bookkeeping` | the arrival, and `agent-partner-*` | `agent-invoice`, and its sign |
| `filing` | `agent-categorized-bookkeeping` | the move to `Providers/<partner>/Invoices`, and `agent-filed` |
| `summarizing` | `agent-categorized-bookkeeping` | a card, and `agent-summarized` |

`live/mailbox-agents/chain.py` runs them on the test account.
