"""What the page of a day of the cockpit shows: per instance how many
messages it took up, decided and failed that day, its actions by how
they ended, and the decisions of that day of an agent that declares
which of its labels want the owner, as cards.

A day is a day in the cockpit's time zone, from its midnight to the
next, so a day of a clock change has 23 or 25 hours. The states keep
their times in UTC, so only the two edges of the span are its. The page
reads the states as the other pages do, through the store alone, and
asks no model. Every text from a state or a mail passes
``text_values.escaped`` here, as in :mod:`.views`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, tzinfo

from pydantic import ValidationError

from benethos_mailbox_common.times import shown

from ..errors import MailboxAgentError
from ..records import Decision, Headline, MessageRef
from ..runtime.review import headlines
from ..store import Day, DayAction, DayDecision, Instance
from . import views
from .views import link_part, safe_text, sender_of

__all__ = [
    "Card",
    "DayPage",
    "DayRow",
    "Ended",
    "card_of",
    "day_of",
    "headlines_of",
    "latest",
    "page",
]

ONE_DAY = timedelta(days=1)
# The most cards of one instance the page shows. Cards show for an
# agent that declares which of its labels want the owner.
CARDS = 50

# How an action of the day with no end shows: whether it was carried out,
# in the words of the other pages, by the action.
_OPEN = {"send_forward": "waiting", "hand_over": "accepted"}


@dataclass(frozen=True, slots=True)
class Ended:
    """How many actions of one kind ended one way that day."""

    action: str
    end: str
    count: int


@dataclass(frozen=True, slots=True)
class Card:
    """One decision that day of an agent that declares ``wants_owner``,
    with the subject and the sender when the mailbox service was asked
    and answered. ``link`` is the address of its message below the page
    of its instance."""

    account_id: str
    message_id: str
    link: str
    at: datetime
    label: str
    sender: str | None
    subject: str | None
    fields: tuple[views.Fact, ...]


@dataclass(frozen=True, slots=True)
class DayRow:
    """One instance on the page of a day."""

    name: str
    link: str
    agent: str
    taken_up: int = 0
    decided: int = 0
    failed: int = 0
    ended: tuple[Ended, ...] = ()
    cards: tuple[Card, ...] = ()
    problem: str | None = None


@dataclass(frozen=True, slots=True)
class DayPage:
    """The page of ``day``, with the day before and the day after, none
    after today. ``unanswered``: the mailbox service was asked for the
    cards and did not answer, so they show their ids alone."""

    day: date
    before: date
    after: date | None
    rows: tuple[DayRow, ...]
    unanswered: bool = False

    @property
    def cards(self) -> bool:
        return any(row.cards for row in self.rows)


def day_of(text: str) -> date | None:
    """The day ``text`` names as ``YYYY-MM-DD``, or None. None as well for
    the first day of the calendar, which has no day before to lead to."""
    try:
        found = date.fromisoformat(text)
    except ValueError:
        return None
    return found if text == found.isoformat() and found > date.min else None


def _end(action: DayAction) -> str:
    if action.ended is not None:
        return views.ENDS.get(action.ended, action.ended)
    if action.executed:
        return _OPEN.get(action.action, "done")
    return "recorded"


def _ended(actions: tuple[DayAction, ...]) -> tuple[Ended, ...]:
    found: dict[tuple[str, str], int] = {}
    for action in actions:
        key = (action.action, _end(action))
        found[key] = found.get(key, 0) + action.count
    return tuple(
        Ended(safe_text(name), safe_text(end), count)
        for (name, end), count in found.items()
    )


def latest(decisions: Iterable[DayDecision]) -> list[DayDecision]:
    """The newest decision of each message, the newest first. A message is
    decided again after a change of its prompt, as by ``backfill``, and
    shows as one card with what it was decided last."""
    found: dict[MessageRef, DayDecision] = {}
    for decision in sorted(decisions, key=lambda d: d.at, reverse=True):
        found.setdefault(decision.ref, decision)
    return list(found.values())


def card_of(decision: DayDecision, headline: Headline | None) -> Card | None:
    try:
        found = Decision.model_validate(decision.result)
    except ValidationError:
        return None
    ref = decision.ref
    return Card(
        account_id=safe_text(ref.account_id),
        message_id=safe_text(ref.message_id),
        link=f"{link_part(ref.account_id)}/{link_part(ref.message_id)}",
        at=decision.at,
        label=safe_text(found.label),
        sender=sender_of(headline),
        subject=None if headline is None else safe_text(headline.subject),
        fields=tuple(
            views.Fact(safe_text(name), safe_text(value))
            for name, value in found.fields.items()
        ),
    )


def span(day: date, zone: tzinfo) -> tuple[datetime, datetime]:
    """The day ``day`` in ``zone``, from its midnight up to the next, in
    UTC as the states keep their times."""
    since = shown.midnight(day, zone)
    until = shown.midnight(day + ONE_DAY, zone)
    return since.astimezone(UTC), until.astimezone(UTC)


def _read(file: Instance, since: datetime, until: datetime) -> tuple[str, Day]:
    with file.open() as store:
        profile = store.profile()
        agent = "" if profile is None else profile.agent
        cards = CARDS if views.wants(agent) else 0
        return agent, store.day(since, until, decisions=cards)


async def headlines_of(
    mailbox: views.MailboxFactory | None, refs: list[MessageRef]
) -> tuple[dict[MessageRef, Headline], bool]:
    """Subject and sender of ``refs``, and whether the service was asked
    and did not answer."""
    if mailbox is None or not refs:
        return {}, False
    try:
        async with mailbox() as reader:
            return await headlines(reader, refs), False
    except MailboxAgentError:
        return {}, True


async def page(
    files: list[Instance],
    mailbox: views.MailboxFactory | None,
    day: date,
    now: datetime,
    zone: tzinfo = UTC,
) -> DayPage:
    """The page of ``day`` in ``zone`` over ``files``, its cards with
    subject and sender only when ``mailbox`` is given and answers."""
    since, until = span(day, zone)
    read: list[tuple[Instance, str, Day | None, str | None]] = []
    for file in files:
        try:
            agent, taken = _read(file, since, until)
        except MailboxAgentError as exc:
            read.append((file, "", None, safe_text(exc.message)))
            continue
        read.append((file, agent, taken, None))
    refs = [d.ref for _, _, taken, _ in read if taken for d in taken.decisions]
    named, unanswered = await headlines_of(mailbox, refs)
    rows = []
    for file, agent, found, problem in read:
        name, link = safe_text(file.name), link_part(file.name)
        if found is None:
            rows.append(DayRow(name, link, safe_text(agent), problem=problem))
            continue
        cards = (card_of(d, named.get(d.ref)) for d in latest(found.decisions))
        rows.append(
            DayRow(
                name,
                link,
                safe_text(agent),
                taken_up=found.taken_up,
                decided=found.decided,
                failed=found.failed,
                ended=_ended(found.actions),
                cards=tuple(card for card in cards if card is not None),
            )
        )
    today = now.astimezone(zone).date()
    after = day + ONE_DAY
    return DayPage(
        day=day,
        before=day - ONE_DAY,
        after=after if after <= today else None,
        rows=tuple(rows),
        unanswered=unanswered,
    )
