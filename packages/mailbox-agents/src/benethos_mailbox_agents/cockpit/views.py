"""What a page of the cockpit shows, read from the states of the
instances, in files or on a server.

Each state is opened read-only for one request and closed after it, and
read through the methods of the store alone. A state that cannot be
read, or is of a newer schema, is a row with its reason, never an error
of the page. Everything from a state or a mail is foreign text:
each such value passes ``text_values.escaped`` here, before a page draws
it, and the pages escape it once more as HTML.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from urllib.parse import quote

from benethos_mailbox_common.mail import addresses
from benethos_mailbox_common.values import text as text_values

from ..contract import Actor, discover
from ..errors import (
    ConfigError,
    MailboxAgentError,
    StateFileError,
    UnavailableError,
)
from ..records import Decision, Headline, MessageRef, OpenItem, Profile
from ..runtime.health import window_of
from ..runtime.model import start_of_day
from ..runtime.review import Entry, Headlines, entry
from ..store import ActionRow, Instance, Position
from .words import end_tag, named_as

__all__ = [
    "ENDS",
    "Act",
    "Choice",
    "Count",
    "Detail",
    "Fact",
    "Item",
    "MailboxFactory",
    "Quote",
    "UNREADABLE",
    "Result",
    "Results",
    "Row",
    "StepLine",
    "link_part",
    "message",
    "result_of",
    "row",
    "safe_text",
    "sender_of",
    "unreadable",
]

# Opens the mailbox service for the length of one request.
MailboxFactory = Callable[[], AbstractAsyncContextManager[Headlines]]

# How much of the fields of a decision a row of an instance shows.
FIELDS_SHOWN = 120
# How far back the overview counts the decisions per label.
LABELS_SINCE = timedelta(hours=24)
# What a state that cannot be read raises: a row with its reason.
UNREADABLE = (ConfigError, StateFileError, UnavailableError)


def safe_text(text: str | None) -> str:
    """``text`` as a page may show it, empty for None."""
    return text_values.escaped(text or "")


def link_part(value: str) -> str:
    """``value`` as one part of an address, a slash in it as well."""
    return quote(value, safe="")


@dataclass(frozen=True, slots=True)
class Fact:
    name: str
    value: str | datetime


@dataclass(frozen=True, slots=True)
class Count:
    name: str
    count: int


@dataclass(frozen=True, slots=True)
class Choice:
    """One choice of a filter: ``value`` as the state keeps it, which the
    address carries, ``name`` as a page shows it, and how many hold it."""

    value: str
    name: str
    count: int


@dataclass(frozen=True, slots=True)
class Item:
    """An open item of an agent that follows a message."""

    account_id: str
    message_id: str
    opened: datetime
    due: datetime
    keyword_set: bool
    link: str = ""


@dataclass(frozen=True, slots=True)
class Row:
    """One instance: a line of the overview, and the head of its page.
    ``link`` is its name as a part of an address."""

    name: str
    link: str
    agent: str
    kind: str
    stage: str
    version: str
    state: str
    progress: datetime | None
    counts: tuple[Count, ...] = ()
    labels: tuple[Count, ...] = ()
    model_calls: int = 0
    due: int = 0
    problem: str | None = None
    facts: tuple[Fact, ...] = ()
    items: tuple[Item, ...] = ()


@dataclass(frozen=True, slots=True)
class Act:
    action: str
    argument: str
    stage: str
    executed: bool
    at: datetime
    # The action in words, as the overview counts it: carried out, or a
    # plan while a forward is not sent yet.
    named: str
    # How a forward sent stands: waiting, sent, failed, unclear, cancelled
    # or gone. None for every other action.
    end: str | None = None
    # Why an action recorded only was held, in words. None for one carried
    # out, and for one recorded before the state kept the reason.
    held: str | None = None
    # The class of its tag, of those the stylesheet has: ok, warn, bad.
    # Empty for an action not carried out.
    tag: str = ""


# How a send or a hand-over ended, in the words of the pages, by the end
# the state keeps. Any other end shows as it is kept.
ENDS = {"unknown": "unclear", "unanswered": "no answer yet"}


# The words of why an action was held, as the state keeps it.
HELD = {
    "hold": "held by its group",
    "sender_check": "the sender check did not pass",
    "stage": "by the stage",
}


@dataclass(frozen=True, slots=True)
class Result:
    """One message an agent took up, with subject and sender when the
    mailbox service could be asked. ``link`` is the address of its page
    below the page of its instance, made from the ids as they are."""

    account_id: str
    message_id: str
    link: str
    created: datetime
    state: str
    sender: str | None
    subject: str | None
    label: str | None
    source: str
    model: str
    refused: str | None
    baseline: str | None
    actions: tuple[Act, ...]
    fields: str = ""


@dataclass(frozen=True, slots=True)
class Results:
    """A page of the messages of an instance. ``unanswered``: the mailbox
    service was asked and did not answer, so they show their ids alone.
    ``count``: how many match, ``older``: where the next page starts, when
    one follows. ``keywords`` and ``labels``: the choices to narrow by,
    ``without``: how many were decided or done without a keyword."""

    items: tuple[Result, ...]
    unanswered: bool = False
    count: int = 0
    older: Position | None = None
    keywords: tuple[Choice, ...] = ()
    labels: tuple[Choice, ...] = ()
    without: int = 0

    @property
    def fields(self) -> bool:
        """Whether a row has fields, so the page shows their column."""
        return any(item.fields for item in self.items)


@dataclass(frozen=True, slots=True)
class Quote:
    field: str
    value: str
    quote: str
    found: bool | None


@dataclass(frozen=True, slots=True)
class StepLine:
    step: str
    prompt_version: str
    model: str
    tokens_in: int
    tokens_out: int
    duration_ms: int
    at: datetime


@dataclass(frozen=True, slots=True)
class Detail:
    """One result with everything the state file holds of it."""

    result: Result
    fields: tuple[Fact, ...]
    details: tuple[Fact, ...]
    evidence: tuple[Quote, ...]
    steps: tuple[StepLine, ...]
    unanswered: bool = False


@functools.cache
def _kinds() -> dict[str, tuple[str, str]]:
    """The kind and the description of each agent this version knows."""
    return {
        name: ("actor" if issubclass(cls, Actor) else "classifier", cls.description)
        for name, cls in discover().items()
    }


@dataclass(frozen=True, slots=True)
class Wants:
    """What an agent declares of the owner: the labels of a decision that
    ask something of the owner, and the field that says by when, if any."""

    labels: frozenset[str]
    due: str | None


@functools.cache
def wants(agent: str) -> Wants | None:
    """What agent ``agent`` declares of the owner, or None when it declares
    nothing or this version does not know it."""
    cls = discover().get(agent)
    if cls is None or not cls.wants_owner:
        return None
    return Wants(cls.wants_owner, cls.due_field)


def _facts(profile: Profile, description: str) -> tuple[Fact, ...]:
    accounts = ", ".join(profile.accounts) or "every account of the user"
    found = (
        ("Agent", profile.agent),
        ("Instance", profile.instance or "none"),
        ("What it does", description),
        ("Version of the agent", profile.agent_version),
        ("Version of the package", profile.package_version),
        ("Stage", profile.stage),
        ("Accounts", accounts),
        ("Keyword", profile.keyword),
        ("Seconds between polls", f"{profile.poll_seconds:g}"),
        (
            "Seconds the gateway may send nothing",
            f"{profile.gateway_timeout_seconds:g}",
        ),
        ("Model alias", profile.model_alias or "none"),
        ("Prompt version", profile.prompt_version or "none"),
    )
    facts = tuple(Fact(name, safe_text(value)) for name, value in found)
    return (*facts, Fact("Started", profile.started))


def _state(
    found: Instance, profile: Profile | None, progress: datetime | None, now: datetime
) -> str:
    if found.stopped():
        return "stopped"
    if profile is None:
        return "no profile yet"
    window = window_of(profile.poll_seconds, profile.gateway_timeout_seconds)
    if progress is not None and now - progress <= window:
        return "healthy"
    return "silent"


def _item(item: OpenItem) -> Item:
    return Item(
        safe_text(item.ref.account_id),
        safe_text(item.ref.message_id),
        item.opened,
        item.due,
        item.keyword_set,
        f"{link_part(item.ref.account_id)}/{link_part(item.ref.message_id)}",
    )


def row(file: Instance, now: datetime) -> Row:
    """The instance ``file`` as the overview and its page show it."""
    try:
        with file.open() as store:
            profile = store.profile()
            progress = store.progress()
            counts = store.counts()
            labels = store.labels_since(now - LABELS_SINCE)
            calls = store.model_calls_since(start_of_day(now))
            due = len(store.due_items(now))
            items = tuple(_item(item) for item in store.open_items())
    except MailboxAgentError as exc:
        return Row(
            name=safe_text(file.name),
            link=link_part(file.name),
            agent="",
            kind="",
            stage="",
            version="",
            state="unreadable",
            progress=None,
            problem=safe_text(exc.message),
        )
    agent, kind, description, stage, version = safe_text(file.name), "", "", "", ""
    facts: tuple[Fact, ...] = ()
    if profile is not None:
        agent, stage, version = profile.agent, profile.stage, profile.agent_version
        kind, description = _kinds().get(agent, ("unknown to this version", ""))
        facts = _facts(profile, description)
    return Row(
        name=safe_text(file.name),
        link=link_part(file.name),
        agent=safe_text(agent),
        kind=kind,
        stage=safe_text(stage),
        version=safe_text(version),
        state=_state(file, profile, progress, now),
        progress=progress,
        counts=tuple(Count(state, count) for state, count in counts.items()),
        labels=tuple(Count(safe_text(label), count) for label, count in labels.items()),
        model_calls=calls,
        due=due,
        facts=facts,
        items=items,
    )


def sender_of(message: Headline | None) -> str | None:
    if message is None or message.sender is None:
        return None
    return safe_text(addresses.readable(message.sender.name, message.sender.email))


def _act(row: ActionRow) -> Act:
    end = None
    tag = "ok" if row.executed else ""
    if row.action == "send_forward" and (row.executed or row.ended):
        end = ENDS.get(row.ended or "", row.ended or "waiting")
        if row.executed:
            tag = end_tag(row.ended)
    held = None if row.held is None else safe_text(HELD.get(row.held, row.held))
    return Act(
        safe_text(row.action),
        safe_text(row.argument),
        safe_text(row.stage),
        row.executed,
        row.at,
        safe_text(named_as(row.action, row.executed, row.ended)),
        end,
        held,
        tag,
    )


def result_of(entry: Entry) -> Result:
    decision: Decision | None = entry.decision
    return Result(
        account_id=safe_text(entry.row.ref.account_id),
        message_id=safe_text(entry.row.ref.message_id),
        link=f"{link_part(entry.row.ref.account_id)}/{link_part(entry.row.ref.message_id)}",
        created=entry.row.created,
        state=entry.row.state,
        sender=sender_of(entry.message),
        subject=None if entry.message is None else safe_text(entry.message.subject),
        label=None if decision is None else safe_text(decision.label),
        source="" if decision is None else decision.source,
        model=safe_text(entry.model),
        refused=None
        if decision is None or decision.refused is None
        else safe_text(decision.refused),
        baseline=None if entry.baseline is None else safe_text(entry.baseline.label),
        actions=tuple(_act(action) for action in entry.actions),
        fields="" if decision is None else _shown(decision.fields),
    )


def _shown(fields: dict[str, str]) -> str:
    """The fields of a decision in one line, as a row shows them: the
    first :data:`FIELDS_SHOWN` characters, cut before they are escaped."""
    line = " · ".join(f"{name}: {value}" for name, value in fields.items())
    if len(line) > FIELDS_SHOWN:
        line = line[: FIELDS_SHOWN - 1].rstrip() + "…"
    return safe_text(line)


def unreadable(found: Row, exc: MailboxAgentError) -> Row:
    """``found``, whose state failed after its row was read, with the
    reason."""
    return replace(found, state="unreadable", problem=safe_text(exc.message))


def _detail(entry: Entry, steps: list[StepLine], unanswered: bool) -> Detail:
    decision = entry.decision
    fields = (
        ()
        if decision is None
        else tuple(
            Fact(safe_text(name), safe_text(value))
            for name, value in decision.fields.items()
        )
    )
    details = (
        ()
        if decision is None
        else tuple(
            Fact(safe_text(name), safe_text(value))
            for name, value in decision.details.items()
        )
    )
    evidence = (
        ()
        if decision is None
        else tuple(
            Quote(
                safe_text(item.field),
                safe_text(item.value),
                safe_text(item.quote),
                item.found,
            )
            for item in decision.evidence
        )
    )
    return Detail(result_of(entry), fields, details, evidence, tuple(steps), unanswered)


async def message(
    file: Instance, ref: MessageRef, mailbox: MailboxFactory | None
) -> Detail | None:
    """One message of ``file`` with its decision, its evidence, its steps
    and its actions. None when the agent never took it up."""
    with file.open() as store:
        found = store.message(ref)
        if found is None:
            return None
        steps = [
            StepLine(
                step.step,
                safe_text(step.prompt_version),
                safe_text(step.model),
                step.tokens_in,
                step.tokens_out,
                step.duration_ms,
                step.at,
            )
            for step in store.steps(ref)
        ]
        taken, unanswered = None, False
        if mailbox is not None:
            try:
                async with mailbox() as reader:
                    taken = await entry(store, reader, found)
            except MailboxAgentError:
                unanswered = True
        if taken is None:
            taken = await entry(store, None, found)
    return _detail(taken, steps, unanswered)
