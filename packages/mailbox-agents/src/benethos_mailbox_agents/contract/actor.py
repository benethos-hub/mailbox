"""``Actor``: an agent that acts on mail by its keywords, by a list its
owner wrote, without a model and without reading what a mail says.

An actor sees a message as :class:`Placed` alone: where it lies, which
keywords it carries, the sender check, and whether it came from some
addresses. It names the setting and the model of its list, and writes
two narrow methods, :meth:`Actor.rule` and :meth:`Actor.act`. The base
reads the list, says from it which keywords the actor waits for, and
puts the two together into the methods of :class:`Agent`, so an actor
runs through the step runner and the executor as any agent does. The code
keeps the narrow view, not a right of the mailbox service: the service
has no right to read the metadata of a mail alone. See
docs/mailbox-agents/concept/agent-contract.md.
"""

from __future__ import annotations

import json
from abc import abstractmethod
from collections import Counter
from functools import cached_property
from typing import Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel

from benethos_mailbox_common.values import secret

from ..errors import ConfigError, ContractError
from ..records import DISCARD_ROLES, OWN_ROLES, Decision, MailMessage
from ..settings import PREFIX
from .agent import ActionRequest, Agent, Route, Shown, Trigger
from .context import Context
from .lists import RuleList, load_list
from .placed import Placed

__all__ = ["PASSED_BY", "Actor", "list_version"]

# The folders an actor never acts in: the owner discarded the mail there,
# or it is the owner's own, being written or sent.
PASSED_BY = DISCARD_ROLES | OWN_ROLES

# The methods the base puts together from rule and act. An actor that
# wrote one of them would read the mail itself or ask a model.
_PROVIDED = ("admit", "baseline", "decide", "effect", "decide_again", "refresh")

LT = TypeVar("LT", bound=RuleList[Any])


def list_version(listed: BaseModel) -> str:
    """The version of a list an actor reads, as ``list-`` and twelve
    characters of a digest of the list in JSON with sorted keys: the same
    list gives the same version, a changed one a new one."""
    normal = json.dumps(listed.model_dump(mode="json"), sort_keys=True)
    return "list-" + secret.digest(normal)[:12]


class Actor(Agent, Generic[LT]):
    """An agent that acts on mail by its keywords, by a list: no model,
    nothing of what a mail says. A new message is taken up when it
    carries a keyword the actor waits for, else it ends ``skipped``, and
    an update that shows it with one takes it up again. ``backfill``
    takes up the mail that carries one already."""

    triggers: ClassVar[Trigger] = Trigger(
        routes={"message.created": Route.DECIDE, "message.updated": Route.OBSERVE}
    )
    # The setting that names the file of its list, by its field name in
    # Settings, and the model of the list. An actor that reads no list,
    # as one of a test, writes waiting itself.
    list_setting: ClassVar[str] = ""
    list_model: type[LT]
    # What became of the messages of a rule, in the order a report names
    # it, each as fate names it. None by default: no lines.
    fates: ClassVar[tuple[str, ...]] = ()

    # -- its list ------------------------------------------------------------------

    def prepare(self) -> None:
        """Read the list now, so a wrong one stops the start."""
        if self.list_setting:
            _ = self.rules

    @cached_property
    def rules(self) -> LT:
        """The list, read once."""
        path = getattr(self.settings, self.list_setting, None)
        if path is None:
            raise ConfigError(f"{PREFIX}{self.list_setting.upper()} is not set")
        return load_list(path, self.list_model, self.name)

    @property
    def prompt_version(self) -> str:
        """``v1-`` and the version of the list, worked out from the list
        whenever it is read: a changed list is new work. None for an actor
        that reads no list."""
        return "v1-" + list_version(self.rules) if self.list_setting else ""

    def waiting(self) -> tuple[str, ...]:
        """The keywords its list waits for, as patterns."""
        return self.rules.waiting()

    def checks_senders(self) -> bool:
        """Whether a rule of its list waits for a passed sender check."""
        return bool(self.list_setting) and self.rules.checks_senders()

    def carries_own(self, placed: Placed) -> bool:
        """Whether the message carries the agent's own keyword, case aside:
        for :meth:`takes`."""
        own = self.keyword.casefold()
        return any(keyword.casefold() == own for keyword in placed.keywords)

    # -- to write --------------------------------------------------------------

    @abstractmethod
    def rule(self, placed: Placed) -> Decision:
        """Which rule of its list holds for the message: a decision of the
        source ``baseline``, labelled ``rule-<n>`` by the place of the rule
        from 1, or ``none``. Code only."""

    @abstractmethod
    def act(self, decision: Decision, placed: Placed) -> list[ActionRequest]:
        """The actions that follow from ``decision`` for the message."""

    def takes(self, placed: Placed) -> bool:
        """Whether the message is one for the actor at all, beside the
        keyword it waits for. Yes by default."""
        return True

    def fate(self, item: Shown) -> str:
        """What became of a message a rule held for, one of :attr:`fates`,
        for the lines of :meth:`summarize`. ``left`` by default."""
        return "left"

    def summarize(self, shown: list[Shown]) -> list[str]:
        """Per rule, as ``rule-<n>``, how many messages met each of
        :attr:`fates`, in that order."""
        counted: dict[str, Counter[str]] = {}
        for item in shown:
            label = item.decision.label
            if label != "none":
                counted.setdefault(label, Counter())[self.fate(item)] += 1
        if not counted or not self.fates:
            return []
        lines = ["rules:"]
        for label in sorted(counted, key=lambda name: int(name.split("-")[1])):
            fates = counted[label]
            said = ", ".join(f"{fates[f]} {f}" for f in self.fates if fates[f])
            lines.append(f"  {label}: {said}")
        return lines

    # -- provided ----------------------------------------------------------------

    def admit(self, message: MailMessage) -> bool:
        """A message that carries a keyword the actor waits for, lies in
        none of :data:`PASSED_BY`, and that :meth:`takes` takes."""
        placed = Placed.of(message)
        if not any(self.waits_for(keyword) for keyword in placed.keywords):
            return False
        if any(folder.role in PASSED_BY for folder in placed.folders):
            return False
        return self.takes(placed)

    def baseline(self, message: MailMessage) -> Decision:
        return self.rule(Placed.of(message))

    async def decide(self, message: MailMessage, context: Context) -> Decision:
        return self.rule(Placed.of(message))

    async def effect(
        self, decision: Decision, message: MailMessage, context: Context
    ) -> list[ActionRequest]:
        return self.act(decision, Placed.of(message))

    def decide_again(self, message: MailMessage) -> bool:
        """An update that shows a message the actor admits now: decided
        again, as a keyword set since may change which rule holds."""
        return self.admit(message)

    def refresh(self, stored: Decision, message: MailMessage) -> Decision:
        """The rule worked out anew: a decision of an actor is code only,
        so the one stored does not count."""
        return self.rule(Placed.of(message))

    @classmethod
    def validate_definition(cls) -> None:
        """Beside the rules of every agent: no model call in the limits,
        and none of the methods the base puts together written anew."""
        super().validate_definition()
        if cls.limits.model_calls_per_message or cls.limits.model_calls_per_day:
            raise ContractError(f"{cls.name}: an actor asks no model")
        written = [
            name for name in _PROVIDED if getattr(cls, name) is not getattr(Actor, name)
        ]
        if written:
            raise ContractError(
                f"{cls.name}: an actor writes rule and act, not {', '.join(written)}"
            )
