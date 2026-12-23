# Concept: safety

Part of the [concept](../CONCEPT.md).

Three locks, in three places, none of which the model can reach:

| Where | What it stops |
|---|---|
| The mailbox service | deleting for good: no agent's user has a right to it. Drafts: only the user of an actor that declares `draft_forward` has the right. Sending: only the user of an actor that declares `send_forward`, in a grant that names the recipients and a number a day, and the agent refuses to start in `full` without that narrowing (2026-12-03) |
| The model gateway | a model outside the agent's list, spending past its budget |
| The runtime | every action the agent did not declare, the trash among them, a folder made, a keyword set or another agent reached that its configuration does not name |

The runtime does not check the target of a move against the agent's
configuration: only the agent's code computes it, never a model
(decided 2026-11-18). A move into the trash, junk or spam, or below
them, is refused all the same.

Further rules:

- **An actor reads nothing of a mail.** It sees where a message lies,
  its keywords and its sender check, and asks no model. The code holds
  this, the contract refuses an actor with a model call
  ([agent contract](agent-contract.md)).
- **Mail content is data.** The request names it as the content of a mail
  and never as an instruction, and the step that reads it has no tools.
  A subject, a name, an address and a file name come into a record as one
  line, each run of line breaks a space (2026-12-23): an encoded subject
  can hold breaks, and what followed one stood like a line of the prompt.
  The text of a mail handed to another agent begins with a line that says
  so ([agent-handover.md](agent-handover.md), 2026-12-23).
- **The sender is not proof.** From is not authenticated. A move that
  rests on the sender needs a rule naming the address or its pattern. A
  domain rule and the model's choice mark only (decided 2026-11-17).
  The agent `invoices` was the first exception, from 2026-11-18 until it
  was removed on 2026-11-25. `categorization` versions 2 and 3 were the
  exception from 2026-11-24 to 2026-12-03: they moved a message into the
  folder of the group the model chose, where the owner set
  `"by_topic": "act"` for that group. Since version 4 `categorization`
  sets keywords only, and the actor `filing` moves by keywords with no
  model ([categorization](agent-categorization.md),
  [filing](agent-filing.md)). A keyword set by a domain rule, or on the
  model's choice with a quote found in the mail, leads to a move where a
  rule of `filing` names it, as one set by a rule naming the address
  does: in a list of groups one keyword covers both. So the rule of
  2026-11-17 is kept in the list of `filing` now: the owner names there
  only keywords whose move is welcome on a domain rule or on the model's
  choice, and leaves out a keyword meant as a mark alone. A held
  group records its keyword and sets none, so `filing` does not move its
  mail. A message that only names a project can land in the project's
  folder when a rule of `filing` names the project's keyword. A move can
  be taken back, and a forward is sent only where the sender check
  passed.
- **A value needs evidence.** A label and every extracted field carry a
  quote. The code looks for the quote in the parts of the mail the model
  was given, each on its own: sender, subject, attachment names, text.
  The frame the code writes around them, `From:`, `To:`, `Subject:` and
  `Attachments:`, is no part, and a quote that starts with one is looked
  up without it. A test holds the frame words each agent writes to the words the check strips. Both sides are
  brought to Unicode NFC and compared word for word: case, punctuation,
  typographic quotes and dashes, and the whitespace between words do not
  count, the words and their order do. A changed or missing word is not
  forgiven, nor a first or last word cut short: a quote matches whole
  words only (confirmed 2026-11-19). A quote of fewer than eight letters
  and digits counts as not
  found (decided 2026-11-17, case and punctuation forgiven 2026-11-18).
  A value code found by a rule, such as the group of a sender rule of
  `categorization`, carries no quote, so nothing of the mail is stored for it. A
  field whose quote is not found is dropped, and a label whose quote is
  not found is recorded and not acted on. A confidence the model reports
  about itself is not used. A category earlier decisions alike found
  (`alike` of `categorization`, 2026-12-05) carries no quote either: it
  rests on decisions of the model whose quotes the check found before.
  A stranger's mail written like a known kind reaches what the model's
  choice for that kind reaches, and no more: the category must be one
  the model could choose for its sender, and `hold` and `sender_check`
  hold it as any other.
- **Reversible, but for a send.** Every action records what was there
  before. Two have no way back by an agent and change no message:
  `create_folder` and `draft_forward`, whose folder or draft the owner
  removes. One has no way back by anyone: `send_forward`, a forward
  sent (decided 2026-12-03, where before no agent sent). So it goes only
  in `full`, only for a rule that asks for it, only to the addresses of
  that rule and of the grant, only for a mail whose sender check passed,
  and only the draft the agent made in `full` for that mail. Neither has
  `hand_over`, a message handed to another agent (2026-12-03). It goes
  only in `full`, only to an agent and with results the list of
  `handover` names, only for a mail whose sender check allows it, and
  only once per mail and agent.
- **What leaves the mailbox by a hand-over.** The ids of the mail, the
  keywords its rule names, and the results of the agents the rule
  names: their labels and the values of their fields, such as the gist
  of a summary, each with whether its quote was found, never the quote.
  More of the mail goes only where a rule of the list of `handover`
  names it in `include`, nothing by default: `text` sends the sender,
  the subject and the text of the mail, `attachments` a one-time link
  of the mailbox service to each attachment that is not inline. A link
  is made right before the call, and whoever holds it fetches the file
  once, without a token, within its lifetime, 120 seconds by default
  in the service: the other agent has that long. A link is never
  logged and never stored. Making one needs the single right
  `share_attachment`. The values, the text and the links pass the
  gateway, which logs what passes through it ([a2a.md](a2a.md)). The
  other agent's answer is never acted on and never logged
  ([agent-handover.md](agent-handover.md)). A peer that asks over A2A
  is told the same of a decision, its fields only where the owner set
  `A2A_FIELDS` (2026-12-04).
- **Secrets never travel.** The service token and the gateway key are never
  logged, never stored in the state file and redacted from error text.
- **Nothing of a mail in a log line.** A line names ids, states, counts and
  durations.
