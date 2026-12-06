"""``Agent``: the base every agent implements, and what it declares.

Every agent package defines exactly one concrete subclass in its
``agent.py``. The class attributes are validated when the class is
instantiated, so a mistake in a declaration stops the process at its
start rather than at the first message. See
docs/mailbox-agents/concept/agent-contract.md.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import ClassVar

from ..errors import ConfigError, ContractError
from ..records import (
    EVENTS,
    Decision,
    Event,
    EventType,
    FolderRef,
    MailMessage,
)
from ..settings import KEYWORD_FORM, Settings
from .actions import Action, ActionRequest, Included
from .context import Context
from .exemplars import NO_EXEMPLARS, Exemplars
from .waiting import waits_for

__all__ = [
    "KEYWORD_FORM",
    "NAME_PATTERN",
    "Agent",
    "Limits",
    "Route",
    "Shown",
    "TracePart",
    "Trigger",
    "state_name",
]

NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
# The events by which an agent that waits for keywords is shown a message:
# a new one, and one given a keyword since.
_BY_KEYWORD = frozenset({"message.created", "message.updated"})


class Route(StrEnum):
    """What the runtime does with an event an agent selected.

    ``decide`` records the message as ``pending`` and runs the steps once
    per message, prompt version and model. ``observe`` fetches the message
    and asks :meth:`Agent.observe` at once, with no model and no record of
    its own, for an event that may come many times for one message.
    """

    DECIDE = "decide"
    OBSERVE = "observe"


@dataclass(frozen=True, slots=True)
class Trigger:
    """The feed events an agent wants, each with the route it takes, and
    whether it wants the tick."""

    routes: Mapping[EventType, Route]
    tick: bool = False

    @property
    def events(self) -> frozenset[EventType]:
        """The feed events the agent wants."""
        return frozenset(self.routes)


@dataclass(frozen=True, slots=True)
class Limits:
    """Model calls an agent may make, per message and per day, the
    forwards it may draft per day, and the messages it may hand to other
    agents per day. None of each by default: an agent that asks a model
    names its calls."""

    model_calls_per_message: int = 0
    model_calls_per_day: int = 0
    # The longest quote or value an answer may hold. A longer one is
    # refused as not fitting the schema, so an answer cannot copy the mail
    # into the state file. Checked after parsing: the schema sent to the
    # model does not change.
    answer_text: int = 300
    # The forwards the runtime drafts for the agent per day. Beyond them
    # the action is refused.
    drafts_per_day: int = 0
    # The messages the runtime hands to other agents for the agent per
    # day. Beyond them the action is refused.
    hand_overs_per_day: int = 0
    # The texts the runtime turns into vectors for the agent per day, to
    # find earlier decisions alike. Beyond them none are found.
    embeddings_per_day: int = 0


@dataclass(frozen=True, slots=True)
class TracePart:
    """One part of a decision as a span names it, such as one dimension of
    ``categorization``: its kind and its attributes. An attribute is an id, a
    state, a count or a code, never anything of the mail and never text of
    the owner's configuration such as the name of a category."""

    name: str
    attributes: Mapping[str, str | bool | int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class HandOverRule:
    """One rule of an agent that hands a message to another agent: the
    keywords a message must carry for it, the id of the other agent at the
    gateway, the labels of the agents whose results go along, and what of
    the mail goes along beyond them."""

    keywords: tuple[str, ...]
    to: str
    results: tuple[str, ...] = ()
    include: tuple[Included, ...] = ()


@dataclass(frozen=True, slots=True)
class ShownAction:
    """An action of a message of a report: what it was, whether it was
    carried out, and its argument, such as the keyword it sets."""

    action: Action
    done: bool
    argument: str = ""


@dataclass(frozen=True, slots=True)
class Shown:
    """One message of a report, as an agent's summary sees it: its
    sender's address, fetched for the report, its decision, and its
    actions."""

    sender: str | None
    decision: Decision
    actions: tuple[ShownAction, ...] = ()


class Agent(ABC):
    """Base class of every agent. See docs/mailbox-agents/concept/agent-contract.md."""

    name: ClassVar[str]
    version: ClassVar[str]
    description: ClassVar[str]
    triggers: ClassVar[Trigger]
    actions: ClassVar[frozenset[Action]]
    limits: ClassVar[Limits] = Limits()
    # Settings that must be present before the agent starts, by their
    # field names in Settings.
    requires: ClassVar[tuple[str, ...]] = ()
    # The keyword the agent sets when MAILBOX_AGENTS_KEYWORD is unset.
    default_keyword: ClassVar[str]
    # The labels and field names an evaluation report names in plain text.
    # Any other, such as the name of a group the owner chose, becomes
    # label-<n> or field-<n> there, as a report is versioned. None by
    # default.
    report_labels: ClassVar[frozenset[str]] = frozenset()
    report_fields: ClassVar[frozenset[str]] = frozenset()
    # Whether the agent decides a message alone: its decision on one
    # message reads and writes nothing a decision on another message uses,
    # no thread and no open item. Only then may the loop decide several of
    # its messages at once, as MAILBOX_AGENTS_MODEL_CALLS_AT_ONCE allows.
    # The examples of earlier decisions alike are left out of it: messages
    # decided at once do not see each other's examples, so a result may
    # differ from one decided alone. An agent that asks no model has
    # nothing to decide ahead. False by default.
    decides_alone: ClassVar[bool] = False
    # The labels of a decision that ask something of the owner, such as a
    # mail that wants an answer. A page for the owner, such as the
    # cockpit's, gathers the decisions with one of them and names no
    # agent. Only a classifier declares them. None by default.
    wants_owner: ClassVar[frozenset[str]] = frozenset()
    # The field of such a decision that says by when it is wanted, as the
    # mail says it, so a page can put the nearest first. Only beside
    # wants_owner. None by default.
    due_field: ClassVar[str | None] = None
    # What of its decisions a later mail is compared with, for an agent
    # that finds earlier decisions alike. An agent sets its own in
    # prepare. None by default.
    exemplars: Exemplars = NO_EXEMPLARS

    def __init__(self, settings: Settings) -> None:
        self.validate_definition()
        self.settings = settings
        self.instance = settings.instance
        default = self.default_keyword
        if self.instance:
            default = f"{default}-{self.instance}"
        self.keyword = settings.keyword or default

    @property
    def label(self) -> str:
        """The agent as a log line, a metric and a command name it: its
        name, and its instance after a slash when it has one."""
        return label_of(self.name, self.instance)

    @property
    def state_name(self) -> str:
        """The name of its state file without the suffix: its name, and its
        instance after a dash when it has one."""
        return state_name(self.name, self.instance)

    @property
    def prompt_version(self) -> str:
        """The version of the prompt the model step runs under. A step
        stored under the same message, prompt version and model is not run
        again. A class names a fixed one as a class attribute, an agent
        whose decision rests on a list or a setting works it out from them
        whenever it is read. None by default."""
        return ""

    # -- to implement ---------------------------------------------------------

    def select(self, event: Event) -> Route | None:
        """Whether this event concerns the agent, and how. An agent that
        waits for keywords observes an update, and a new message too
        unless it takes mail on arrival: :meth:`decide_again` then takes
        up one that carries a keyword it waits for. Otherwise the route its
        triggers name for the type of the event. Code only."""
        if self.waiting() and event.type in _BY_KEYWORD:
            if event.type == "message.created" and self.takes_arrivals():
                return Route.DECIDE
            return Route.OBSERVE
        return self.triggers.routes.get(event.type)

    def listens(self, event_type: str) -> bool:
        """Whether the agent is shown events of this type at all: those its
        triggers name, and while it waits for keywords a new message and an
        update."""
        if event_type in self.triggers.events:
            return True
        return event_type in _BY_KEYWORD and bool(self.waiting())

    def takes_arrivals(self) -> bool:
        """For an agent that waits for keywords: whether it also decides a
        new message as it arrives, without one. No by default."""
        return False

    def admit(self, message: MailMessage) -> bool:
        """After the fetch: whether the message is one for this agent, such
        as one in the inbox. Code only. A message not admitted is
        ``skipped``."""
        return True

    @abstractmethod
    def baseline(self, message: MailMessage) -> Decision:
        """The question answered by rules."""

    @abstractmethod
    async def decide(self, message: MailMessage, context: Context) -> Decision:
        """The question answered with the model, at most as many calls as
        the limits allow."""

    @abstractmethod
    async def effect(
        self, decision: Decision, message: MailMessage, context: Context
    ) -> list[ActionRequest]:
        """The actions that follow from a decision the evidence check let
        through."""

    async def observe(
        self, message: MailMessage, context: Context
    ) -> list[ActionRequest]:
        """For an event routed to ``observe``: the actions it calls for."""
        return []

    def decide_again(self, message: MailMessage) -> bool:
        """After ``observe``: whether the message is to be decided again,
        taken up anew as ``backfill`` does. By default one that carries a
        keyword the agent waits for and that it admits now, as a keyword
        set since may change what follows. Code only."""
        if not any(self.waits_for(keyword) for keyword in message.keywords):
            return False
        return self.admit(message)

    def refresh(self, stored: Decision, message: MailMessage) -> Decision:
        """A decision stored before, as it holds for ``message`` now: an
        agent may work out anew what code decides, never what the model
        did. Unchanged by default."""
        return stored

    async def tick(self, now: datetime, context: Context) -> list[ActionRequest]:
        """For agents with deadlines: the actions that are due."""
        return []

    def summarize(self, shown: list[Shown]) -> list[str]:
        """For ``report``: lines about the messages shown, each with its
        sender's address, its decision and its actions. Nothing by
        default."""
        return []

    def backfill_folder(self, folder: FolderRef) -> bool:
        """Whether ``backfill`` takes up the messages of ``folder`` besides
        those of the inbox and of sent mail, such as a folder the agent
        looks in. None by default."""
        return False

    def may_create(self, path: str, folders: Mapping[str, FolderRef]) -> bool:
        """Whether the runtime may make the folder at ``path`` for this
        agent: one its configuration names, such as a folder of its list or
        one above it. ``folders`` are the account's folders by path, for an
        agent whose answer depends on the folder above, such as its role.
        Code only, never from an answer of the model. None by default."""
        return False

    def keywords(self) -> frozenset[str]:
        """The keywords the runtime may set and take off for this agent:
        its own, and those its configuration names, such as the keywords of
        a list. Code only, never from an answer of the model. Its own by
        default."""
        return frozenset({self.keyword})

    def recipients(self) -> frozenset[str]:
        """The addresses the runtime may draft a forward to for this
        agent, in lower case: from its configuration only, never from a
        mail or an answer of the model. None by default."""
        return frozenset()

    def sends_to(self) -> frozenset[str]:
        """The addresses the runtime may send a forward to for this agent,
        in lower case, each one :meth:`recipients` names: from its
        configuration only. None by default, and an agent that names none
        sends nothing, whatever the stage."""
        return frozenset()

    def checks_senders(self) -> bool:
        """Whether a part of what the agent does waits for a passed sender
        check, other than a send: ``status`` then says of each account
        that checks no sender that it is recorded only there. From its
        configuration only. False by default."""
        return False

    def hands_over(self) -> tuple[HandOverRule, ...]:
        """For each rule that hands a message to another agent: the
        keywords it is for, the id of that agent at the gateway, and the
        labels of the agents whose results go along. From its configuration
        only, never from a mail. The runtime hands a message only to an
        agent named here, with results named for it, and ``check`` says
        when a rule sends a result without waiting for a keyword of its
        agent. None by default, and an agent that names none hands on
        nothing, whatever the stage."""
        return ()

    def trace_parts(self, decision: Decision) -> list[TracePart]:
        """The parts of ``decision`` a span of the decision names below it,
        such as the dimensions of ``categorization``. None by default."""
        return []

    def prepare(self) -> None:
        """Read what the agent needs beyond its settings, such as a list
        in a file, and raise a ConfigError if it is wrong. Called once
        before the agent starts, and by ``status``."""
        return None

    def waiting(self) -> tuple[str, ...]:
        """The keywords the agent waits for, as patterns of
        :mod:`.waiting`, as a list that hands over by keywords names them:
        from its configuration only. None by default. ``check`` reads them
        to say which keyword none of the agents named sets."""
        return ()

    def waits_for(self, keyword: str) -> bool:
        """Whether the agent waits for ``keyword``, case aside: one of
        :meth:`waiting`. An agent that waits for its own keyword would set
        itself off: it does not start."""
        return waits_for(self.waiting(), keyword)

    def asks_model(self) -> bool:
        """Whether this agent, as configured, asks a model, so it needs the
        gateway. Asked after :meth:`prepare`. By default whether its limits
        allow a call."""
        return self.limits.model_calls_per_message > 0

    def alone(self, part: str) -> Agent:
        """For ``eval --recognizer``: one part of the agent as an agent of
        its own, scored alone in its own space, such as a recognizer of
        ``categorization``. Raises a ConfigError for a part the agent does not
        have. None by default."""
        raise ConfigError(f"{self.name} has no part to score alone")

    # -- provided -------------------------------------------------------------

    @classmethod
    def validate_definition(cls) -> None:
        """Raise a :class:`ContractError` for a declaration that breaks the
        contract."""
        for attr in (
            "name",
            "version",
            "description",
            "triggers",
            "actions",
            "default_keyword",
        ):
            if not hasattr(cls, attr):
                raise ContractError(f"{cls.__name__}: {attr} must be declared")
        _check_identity(cls)
        _check_declarations(cls)


def label_of(name: str, instance: str | None) -> str:
    """Agent ``name`` in ``instance`` as a line names it: its name, and
    its instance after a slash when it has one."""
    return f"{name}/{instance}" if instance else name


def state_name(name: str, instance: str | None) -> str:
    """The name of the state file of agent ``name`` in ``instance``,
    without the suffix."""
    return f"{name}-{instance}" if instance else name


def _check_identity(cls: type[Agent]) -> None:
    if not NAME_PATTERN.match(cls.name):
        raise ContractError(
            f"{cls.__name__}: the name {cls.name!r} is not lowercase letters, "
            "digits and _"
        )
    package = cls.__module__.split(".")
    if len(package) >= 2 and package[-1] == "agent" and package[-2] != cls.name:
        raise ContractError(
            f"{cls.__name__}: the name {cls.name!r} differs from its package "
            f"{package[-2]!r}"
        )
    if not cls.version or not cls.description:
        raise ContractError(f"{cls.name}: version and description must not be empty")


def _check_declarations(cls: type[Agent]) -> None:
    unknown = set(cls.triggers.events) - EVENTS
    if unknown:
        raise ContractError(f"{cls.name}: unknown events {sorted(unknown)}")
    if not cls.triggers.events and not cls.triggers.tick:
        raise ContractError(f"{cls.name}: triggers name no event and no tick")
    if not isinstance(cls.actions, frozenset) or not all(
        isinstance(a, Action) for a in cls.actions
    ):
        raise ContractError(f"{cls.name}: actions must name actions of the list")
    if cls.limits.model_calls_per_message < 0 or cls.limits.model_calls_per_day < 0:
        raise ContractError(f"{cls.name}: limits must not be negative")
    if cls.decides_alone and cls.limits.model_calls_per_message == 0:
        raise ContractError(
            f"{cls.name}: decides_alone needs a model, it decides nothing ahead"
        )
    if not isinstance(cls.wants_owner, frozenset) or not all(
        isinstance(label, str) and label for label in cls.wants_owner
    ):
        raise ContractError(f"{cls.name}: wants_owner must be a frozenset of labels")
    if cls.due_field is not None and not cls.wants_owner:
        raise ContractError(f"{cls.name}: due_field needs labels in wants_owner")
    fields = set(Settings.model_fields)
    wrong = [name for name in cls.requires if name not in fields]
    if wrong:
        raise ContractError(f"{cls.name}: requires unknown settings {wrong}")
    keyword = cls.default_keyword
    if not KEYWORD_FORM.fullmatch(keyword or ""):
        raise ContractError(
            f"{cls.name}: the default keyword is not one word of lower case "
            "letters, digits and dashes"
        )
