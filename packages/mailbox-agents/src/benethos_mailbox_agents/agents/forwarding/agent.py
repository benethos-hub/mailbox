"""The agent ``forwarding``: an actor that drafts a forward of mail with
certain keywords, by a list its owner wrote, and sends it where a rule
asks for it.

A message is taken up once it carries a keyword the list waits for and
not the agent's own. The first rule that fits gives the addresses and the
form, and the forward is put into the drafts folder of the account, once
per message, at most 20 a day. It is only recorded when the sender check
of the message failed, or did not pass and the rule asks for it, and
nothing is drafted for a message that came from an address of the rule.
A rule with ``send`` asks, for a message whose check passed, for the
draft, its send and the agent's keyword on the message, in that order:
the runtime sends in ``full`` alone. With a check that did not pass the
forward is drafted at most, never sent (decided 2026-12-03). No model,
and nothing of what a mail says: the agent sees it as ``Placed``. See
docs/mailbox-agents/concept/agent-forwarding.md.
"""

from __future__ import annotations

from ...contract import Action, ActionRequest, Actor, Limits, Placed, Shown
from ...records import Decision
from .rules import Rule, Rules

__all__ = ["Forwarding"]


class Forwarding(Actor[Rules]):
    name = "forwarding"
    version = "2"
    description = (
        "Drafts a forward of mail by its keywords, by a list, and sends it "
        "where a rule asks for it. No model, nothing of what a mail says."
    )
    actions = frozenset({Action.DRAFT_FORWARD, Action.SEND_FORWARD, Action.ADD_KEYWORD})
    limits = Limits(drafts_per_day=20)
    requires = ("forwarding_file",)
    list_setting = "forwarding_file"
    list_model = Rules
    fates = ("sent", "drafted", "recorded", "left")
    # Set on a message once the outbox took its forward, so a state file
    # made anew does not send it again (decided 2026-12-03).
    default_keyword = "agent-forwarded"

    def recipients(self) -> frozenset[str]:
        """Every address of the list, and no other."""
        return self.rules.recipients()

    def sends_to(self) -> frozenset[str]:
        """The addresses of the rules that send, and no other."""
        return self.rules.sends_to()

    def takes(self, placed: Placed) -> bool:
        """A message that does not carry the agent's keyword: one carries
        it once the outbox took its forward, and is not forwarded again,
        also by a state file made anew. With the keyword taken off, it is
        forwarded again only by a state file made anew: the state file
        holds the forward too."""
        return not self.carries_own(placed)

    def rule(self, placed: Placed) -> Decision:
        """The first rule that fits, as ``rule-<n>``, else none. The
        details say why nothing would be drafted, as a code, never an
        address."""
        found = self.rules.first(placed.keywords)
        if found is None:
            return Decision(label="none", source="baseline")
        place, rule = found
        return Decision(
            label=f"rule-{place}",
            source="baseline",
            details={"why": _why(rule, placed)},
        )

    def act(self, decision: Decision, placed: Placed) -> list[ActionRequest]:
        """A draft of a forward by the first rule of the list of now: none
        for a message from an address of the rule, recorded only when its
        sender check does not allow it (decided 2026-11-27). For a rule
        that sends, the send and the keyword follow the draft when the
        check passed, and are recorded with it when it does not allow it:
        a check that is ``unknown`` with ``"sender_check": "off"`` drafts,
        never sends (decided 2026-12-03). The runtime takes each as the
        stage allows: the agent compares no stage."""
        found = self.rules.first(placed.keywords)
        if found is None:
            return []
        rule = found[1]
        why = _why(rule, placed)
        if why == "from-recipient":
            return []
        held = why == "sender-check"

        def forward(action: Action) -> ActionRequest:
            return ActionRequest(
                action,
                placed.ref,
                recipients=rule.to,
                forward_as=rule.forward_as,
                why="rule",
                held=held,
                held_for="sender_check" if held else None,
            )

        draft = forward(Action.DRAFT_FORWARD)
        if not rule.send:
            return [draft]
        send = forward(Action.SEND_FORWARD)
        if held:
            return [draft, send]
        if why != "send":
            return [draft]
        mark = ActionRequest(
            Action.ADD_KEYWORD, placed.ref, keyword=self.keyword, why="rule"
        )
        return [draft, send, mark]

    def fate(self, item: Shown) -> str:
        """Sent, drafted and not sent, only recorded, or left without a
        forward."""
        asked = [a for a in item.actions if a.action is Action.DRAFT_FORWARD]
        if any(a.action is Action.SEND_FORWARD and a.done for a in item.actions):
            return "sent"
        if not asked:
            return "left"
        return "drafted" if any(a.done for a in asked) else "recorded"


def _why(rule: Rule, placed: Placed) -> str:
    """Whether a forward follows: ``from-recipient`` for a message that
    came from an address of the rule, which would go back in a loop,
    ``sender-check`` when its check failed or did not pass and the rule
    asks for it, ``send`` for a rule that sends and a check that passed,
    else ``forward``."""
    if placed.sent_by(rule.to):
        return "from-recipient"
    if placed.held(rule.sender_check):
        return "sender-check"
    if rule.send and placed.sender_check == "pass":
        return "send"
    return "forward"
