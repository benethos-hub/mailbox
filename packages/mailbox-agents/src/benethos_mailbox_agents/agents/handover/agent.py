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

from collections import Counter
from functools import cached_property

from ...contract import (
    Action,
    ActionRequest,
    Actor,
    HandOverRule,
    Limits,
    Placed,
    Requires,
    Shown,
    list_version,
)
from ...errors import ConfigError
from ...records import Decision
from ...settings import PREFIX
from .rules import Rule, Rules, load_rules

__all__ = ["Handover"]

# What became of the messages of a rule, in the order a report names it.
FATES = ("handed", "recorded", "left")


class Handover(Actor):
    name = "handover"
    version = "1"
    description = (
        "Hands mail to another agent over A2A by its keywords, by a list, "
        "with the results of the agents it names. No model, nothing of what "
        "a mail says."
    )
    actions = frozenset({Action.HAND_OVER, Action.ADD_KEYWORD})
    limits = Limits(
        model_calls_per_message=0, model_calls_per_day=0, hand_overs_per_day=20
    )
    requires = Requires(settings=("handover_file",))
    # Set on a message once the other agent accepted it, so a later agent
    # can wait for it.
    default_keyword = "agent-handed-over"

    # -- what it reads besides its settings -----------------------------------

    def prepare(self) -> None:
        """Read the list now, so a wrong one stops the start."""
        _ = self.rules

    @cached_property
    def rules(self) -> Rules:
        """The list, read once. Its digest is the version of a decision, so
        a changed list is new work."""
        path = self.settings.handover_file
        if path is None:
            raise ConfigError(f"{PREFIX}HANDOVER_FILE is not set")
        found = load_rules(path)
        self.prompt_version = "v1-" + list_version(found)
        return found

    # -- the actor ------------------------------------------------------------------

    def waiting(self) -> tuple[str, ...]:
        return self.rules.waiting()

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
        own = self.keyword.casefold()
        return not any(keyword.casefold() == own for keyword in placed.keywords)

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
            details={"why": _why(rule, placed)},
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
        held = _why(rule, placed) == "sender-check"
        hand = ActionRequest(
            Action.HAND_OVER,
            placed.ref,
            target=rule.to,
            results=rule.results,
            matched=rule.keywords,
            include=rule.include,
            why="rule",
            held=held,
        )
        if held:
            return [hand]
        mark = ActionRequest(
            Action.ADD_KEYWORD, placed.ref, keyword=self.keyword, why="rule"
        )
        return [hand, mark]

    def summarize(self, shown: list[Shown]) -> list[str]:
        """Per rule, as ``rule-<n>``, how many messages were handed on,
        only recorded, and left without either."""
        counted: dict[str, Counter[str]] = {}
        for item in shown:
            label = item.decision.label
            if label == "none":
                continue
            asked = [a for a in item.actions if a.action is Action.HAND_OVER]
            fate = (
                "left"
                if not asked
                else "handed"
                if any(a.done for a in asked)
                else "recorded"
            )
            counted.setdefault(label, Counter())[fate] += 1
        if not counted:
            return []
        lines = ["rules:"]
        for label in sorted(counted, key=lambda name: int(name.split("-")[1])):
            fates = counted[label]
            said = ", ".join(f"{fates[fate]} {fate}" for fate in FATES if fates[fate])
            lines.append(f"  {label}: {said}")
        return lines


def _why(rule: Rule, placed: Placed) -> str:
    """Whether the message is handed on: ``sender-check`` when its check
    failed, or did not pass and the rule asks for it, else ``hand-over``."""
    if placed.sender_check == "fail":
        return "sender-check"
    if placed.sender_check != "pass" and rule.sender_check == "required":
        return "sender-check"
    return "hand-over"
