"""The agent ``handover``: an actor that hands mail with certain keywords
to another agent over A2A, with the results of the agents its list
names, by a list its owner wrote.

A message is taken up once it carries a keyword the list waits for and
not the agent's own. The first rule that fits names the other agent and
the results that go along. The runtime builds the message from the ids
of the mail, the keywords of the rule and those results, with the text
of the mail and links to its attachments where the rule names them, and
calls in ``full`` alone, once per message and agent, at most 20 a day. The
agent's keyword follows on the message once the other agent accepted. A
message whose sender check failed, or did not pass where the rule asks
for it, is recorded only. No model, and nothing of what a mail says: the
agent sees it as ``Placed``. See
docs/mailbox-agents/concept/agent-handover.md.
"""

from __future__ import annotations

from ...contract import (
    Action,
    ActionRequest,
    Actor,
    HandOverRule,
    Limits,
    Placed,
    Shown,
)
from ...records import Decision
from .rules import Rules

__all__ = ["Handover"]


class Handover(Actor[Rules]):
    name = "handover"
    version = "1"
    description = (
        "Hands mail to another agent over A2A by its keywords, by a list, "
        "with the results of the agents it names. No model, nothing of what "
        "a mail says."
    )
    actions = frozenset({Action.HAND_OVER, Action.ADD_KEYWORD})
    limits = Limits(hand_overs_per_day=20)
    requires = ("handover_file",)
    list_setting = "handover_file"
    list_model = Rules
    fates = ("handed", "recorded", "left")
    # Set on a message once the other agent accepted it, so a later agent
    # can wait for it.
    default_keyword = "agent-handed-over"

    def hands_over(self) -> tuple[HandOverRule, ...]:
        """Each rule of the list, and no other."""
        return tuple(
            HandOverRule(rule.keywords, rule.to, rule.results, rule.include)
            for rule in self.rules.rules
        )

    def takes(self, placed: Placed) -> bool:
        """A message that does not carry the agent's keyword: one carries
        it once it was handed on, and is not handed on again, also by a
        state file made anew."""
        return not self.carries_own(placed)

    def rule(self, placed: Placed) -> Decision:
        """The first rule that fits, as ``rule-<n>``, else none. The
        details say why nothing would be handed on, as a code."""
        found = self.rules.first(placed.keywords)
        if found is None:
            return Decision(label="none", source="baseline")
        place, rule = found
        return Decision(
            label=f"rule-{place}",
            source="baseline",
            details={
                "why": "sender-check" if placed.held(rule.sender_check) else "hand-over"
            },
        )

    def act(self, decision: Decision, placed: Placed) -> list[ActionRequest]:
        """The hand-over by the first rule of the list of now, then the
        agent's keyword. Recorded only, without the keyword, when the sender
        check does not allow it. The runtime takes each as the stage allows,
        and the keyword only after the other agent accepted: the agent
        compares no stage."""
        found = self.rules.first(placed.keywords)
        if found is None:
            return []
        rule = found[1]
        held = placed.held(rule.sender_check)
        hand = ActionRequest(
            Action.HAND_OVER,
            placed.ref,
            target=rule.to,
            results=rule.results,
            matched=rule.keywords,
            include=rule.include,
            why="rule",
            held=held,
            held_for="sender_check" if held else None,
        )
        if held:
            return [hand]
        mark = ActionRequest(
            Action.ADD_KEYWORD, placed.ref, keyword=self.keyword, why="rule"
        )
        return [hand, mark]

    def fate(self, item: Shown) -> str:
        """Handed on, only recorded, or left without either."""
        asked = [a for a in item.actions if a.action is Action.HAND_OVER]
        if not asked:
            return "left"
        return "handed" if any(a.done for a in asked) else "recorded"
