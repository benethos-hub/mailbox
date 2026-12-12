"""What the overview of the cockpit shows, the first page: what needs the
owner, what waits for a sender check that did not pass, what failed, what
was done, what is for the owner's information,
and the agents in one line, over the last seven days in the cockpit's
time zone.

The page names no agent. An agent declares which labels of its
decisions want the owner and which field says by when
(``wants_owner`` and ``due_field``), and the page reads that. It reads
the states through the store alone and asks no model. Every text from a
state or a mail passes ``text_values.escaped`` here, as in
:mod:`.views` and :mod:`.days`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo

from ..errors import MailboxAgentError
from ..records import Headline, MessageRef
from ..store import Day, DayDecision, Done, Instance, Unchecked
from . import days, views
from .views import link_part, safe_text, sender_of

__all__ = [
    "Changed",
    "Failed",
    "Overview",
    "Unverified",
    "Wanted",
    "due_date",
    "page",
]

# The days the page counts back, today among them.
DAYS = 7
# The newest decisions of one instance it reads, those that want the owner
# apart from the others with a cap of their own, the most cards it shows,
# the newest failed messages of one instance it links, and the newest
# actions of one instance held for a sender check that did not pass.
DECISIONS = 200
CARDS = 100
FAILED = 10
UNCHECKED = 20
# The actions whose argument is a name the owner chose, a keyword or a
# folder, so the page counts them by it. Any other counts by itself
# alone: the argument of a forward or a hand-over is an address.
NAMED = frozenset({"add_keyword", "remove_keyword", "move_to_folder", "create_folder"})
# The actions that count as done only once they were sent: carried out,
# they were given to the outbox.
SENT_ONLY = frozenset({"send_forward"})
# What each action carried out means, as the page says it.
MEANS = {
    "add_keyword": "Keyword set",
    "remove_keyword": "Keyword taken off",
    "move_to_folder": "Moved to the folder",
    "create_folder": "Folder made",
    "draft_forward": "Forward drafted",
    "send_forward": "Forward sent",
    "hand_over": "Handed over",
}
# How an action ended that wants a look.
TROUBLE = frozenset({"failed", "unknown", "refused"})

_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:$|[T ])")
_DOTTED = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})?$")
# How far before its decision a day without a year may lie and still be
# that year's.
_BEFORE = timedelta(days=30)


def due_date(text: str | None, decided: date) -> date | None:
    """The day ``text`` names, read narrowly: ``YYYY-MM-DD``, also at the
    start of a date with a time, ``D.M.YYYY``, or ``D.M.`` with the year
    of the decision, the next year when that day lies more than 30 days
    before the decision or that year does not have it, as 29 February.
    Anything else, such as a name of a month or a weekday, is None, and
    so is a day the calendar does not have."""
    found = (text or "").strip()
    try:
        if iso := _ISO.match(found):
            return date(int(iso[1]), int(iso[2]), int(iso[3]))
        if dotted := _DOTTED.fullmatch(found):
            day, month = int(dotted[1]), int(dotted[2])
            if dotted[3]:
                return date(int(dotted[3]), month, day)
            try:
                named: date | None = date(decided.year, month, day)
            except ValueError:
                named = None
            if named is None or named < decided - _BEFORE:
                named = date(decided.year + 1, month, day)
            return named
    except ValueError:
        return None
    return None


@dataclass(frozen=True, slots=True)
class Wanted:
    """A card of an instance: what the day page shows of it, the instance,
    the text of its due field as the state holds it, the day that text
    names when it reads as one, and whether that day lies before today."""

    name: str
    link: str
    card: days.Card
    due_text: str | None = None
    due: date | None = None
    overdue: bool = False


@dataclass(frozen=True, slots=True)
class Unverified:
    """A message whose sender check did not pass, and what waits for it:
    the instance, the action, the keyword when it sets one, when it was
    recorded, and sender and subject when the mailbox service answered.
    Both are the text of a mail that may be forged."""

    name: str
    link: str
    action: str
    keyword: str
    account_id: str
    message_id: str
    message_link: str
    at: datetime
    sender: str | None
    subject: str | None


@dataclass(frozen=True, slots=True)
class Failed:
    """An instance where something wants a look: the messages that ended
    failed, the newest linked, its sends and hand-overs that ended badly,
    and a state stopped or not readable."""

    name: str
    link: str
    failed: int = 0
    refs: tuple[tuple[str, str, str], ...] = ()
    ended: tuple[days.Ended, ...] = ()
    state: str = ""
    problem: str | None = None


@dataclass(frozen=True, slots=True)
class Changed:
    """What was carried out, by what it means and the name it carried,
    such as a keyword or a folder, with the instances that did it."""

    means: str
    argument: str
    count: int
    by: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class Overview:
    """The overview from ``since`` until ``now``. ``wanted_of`` and
    ``informs_of`` count the cards before the cap. ``cut`` names each
    instance whose decisions were more than :data:`DECISIONS`, with how
    many were read and how many there were: the decisions that want the
    owner are read apart, so a cut leaves out cards for the owner's
    information first. ``unanswered``: the mailbox
    service was asked and did not answer, so the cards show their ids
    alone."""

    since: date
    now: datetime
    wanted: tuple[Wanted, ...]
    wanted_of: int
    informs: tuple[Wanted, ...]
    informs_of: int
    failed: tuple[Failed, ...]
    changed: tuple[Changed, ...]
    running: int
    stopped: int
    unreadable: int
    cut: tuple[tuple[str, int, int], ...] = ()
    unanswered: bool = False
    unchecked: tuple[Unverified, ...] = ()

    @property
    def calm(self) -> bool:
        """Nothing needs the owner, nothing waits for a sender check,
        nothing failed and no decision was left unread."""
        return (
            not self.wanted and not self.unchecked and not self.failed and not self.cut
        )


@dataclass(frozen=True, slots=True)
class _Read:
    file: Instance
    row: views.Row
    wants: views.Wants | None = None
    day: Day | None = None
    asks: tuple[DayDecision, ...] = ()
    done: tuple[Done, ...] = ()
    failures: tuple[tuple[str, str, str], ...] = ()
    unchecked: tuple[Unchecked, ...] = ()


def _read(file: Instance, row: views.Row, since: datetime, until: datetime) -> _Read:
    if row.problem is not None:
        return _Read(file, row)
    try:
        with file.open() as store:
            profile = store.profile()
            wants = views.wants("" if profile is None else profile.agent)
            day = store.day(since, until, decisions=DECISIONS if wants else 0)
            asks = (
                store.labelled(since, until, labels=wants.labels, limit=DECISIONS)
                if wants
                else ()
            )
            done = store.done(since, until, named=NAMED, sent_only=SENT_ONLY)
            refs = store.failures(since, until, limit=FAILED)
            held = store.unchecked(since, until, named=NAMED, limit=UNCHECKED)
    except MailboxAgentError as exc:
        return _Read(file, views.unreadable(row, exc))
    failures = tuple(
        (
            safe_text(ref.message_id),
            link_part(ref.account_id),
            link_part(ref.message_id),
        )
        for ref in refs
    )
    return _Read(file, row, wants, day, asks, done, failures, held)


def _unverified(
    read: _Read, held: Unchecked, named: dict[MessageRef, Headline]
) -> Unverified:
    headline = named.get(held.ref)
    return Unverified(
        safe_text(read.file.name),
        link_part(read.file.name),
        safe_text(held.action),
        safe_text(held.argument) if held.action == "add_keyword" else "",
        safe_text(held.ref.account_id),
        safe_text(held.ref.message_id),
        f"{link_part(held.ref.account_id)}/{link_part(held.ref.message_id)}",
        held.at,
        sender_of(headline),
        None if headline is None else safe_text(headline.subject),
    )


def _wanted(
    read: _Read, decision: DayDecision, card: days.Card, today: date, zone: tzinfo
) -> Wanted:
    due = read.wants.due if read.wants else None
    raw = decision.result.get("fields")
    text = raw.get(due) if due and isinstance(raw, dict) else None
    text = text if isinstance(text, str) and text.strip() else None
    when = due_date(text, decision.at.astimezone(zone).date())
    return Wanted(
        safe_text(read.file.name),
        link_part(read.file.name),
        card,
        None if text is None else safe_text(text),
        when,
        when is not None and when < today,
    )


def _order(card: Wanted) -> tuple[int, float]:
    """Dated first, the nearest first, then a text that is no day, then
    none, each of the two the newest first."""
    if card.due is not None:
        return 0, card.due.toordinal()
    return (1 if card.due_text else 2), -card.card.at.timestamp()


def _failed(read: _Read) -> Failed | None:
    name, link = safe_text(read.file.name), link_part(read.file.name)
    if read.row.problem is not None:
        return Failed(name, link, state="unreadable", problem=read.row.problem)
    found = read.day
    ended = tuple(
        days.Ended(
            safe_text(a.action), safe_text(views.ENDS.get(a.ended, a.ended)), a.count
        )
        for a in (found.actions if found else ())
        if a.ended is not None and a.ended in TROUBLE
    )
    failed = found.failed if found else 0
    stopped = read.row.state == "stopped"
    if not failed and not ended and not stopped:
        return None
    state = "stopped" if stopped else ""
    return Failed(name, link, failed, read.failures, ended, state)


def _changed(reads: list[_Read]) -> tuple[Changed, ...]:
    counted: dict[tuple[str, str], int] = {}
    by: dict[tuple[str, str], dict[str, str]] = {}
    for read in reads:
        for done in read.done:
            key = (done.action, done.argument)
            counted[key] = counted.get(key, 0) + done.count
            by.setdefault(key, {})[safe_text(read.file.name)] = link_part(
                read.file.name
            )
    return tuple(
        Changed(
            safe_text(MEANS.get(action, action)),
            safe_text(argument),
            counted[(action, argument)],
            tuple(sorted(by[(action, argument)].items())),
        )
        for action, argument in sorted(counted)
    )


async def page(
    files: list[Instance],
    mailbox: views.MailboxFactory | None,
    now: datetime,
    zone: tzinfo,
) -> Overview:
    """The overview over ``files``, its cards with subject and sender only
    when ``mailbox`` is given and answers."""
    today = now.astimezone(zone).date()
    first = today - timedelta(days=DAYS - 1)
    since = days.span(first, zone)[0]
    reads = [_read(file, views.row(file, now), since, now) for file in files]
    picked: list[tuple[_Read, DayDecision, bool]] = []
    cut = []
    for read in reads:
        if read.day is None or read.wants is None:
            continue
        if read.day.decided > len(read.day.decisions):
            cut.append(
                (safe_text(read.file.name), len(read.day.decisions), read.day.decided)
            )
        labels = read.wants.labels
        others = (
            decision
            for decision in read.day.decisions
            if decision.result.get("label") not in labels
        )
        picked += [
            (read, decision, decision.result.get("label") in labels)
            for decision in days.latest([*read.asks, *others])
        ]
    asked: list[MessageRef] = [decision.ref for _, decision, _ in picked]
    asked += [held.ref for read in reads for held in read.unchecked]
    named, unanswered = await days.headlines_of(mailbox, list(dict.fromkeys(asked)))
    unchecked = sorted(
        (_unverified(read, held, named) for read in reads for held in read.unchecked),
        key=lambda found: -found.at.timestamp(),
    )
    wanted: list[Wanted] = []
    informs: list[Wanted] = []
    for read, decision, wants in picked:
        card = days.card_of(decision, named.get(decision.ref))
        if card is None:
            continue
        (wanted if wants else informs).append(
            _wanted(read, decision, card, today, zone)
        )
    wanted.sort(key=_order)
    informs.sort(key=lambda card: -card.card.at.timestamp())
    shown = wanted[:CARDS]
    return Overview(
        since=first,
        now=now,
        wanted=tuple(shown),
        wanted_of=len(wanted),
        informs=tuple(informs[: CARDS - len(shown)]),
        informs_of=len(informs),
        failed=tuple(gone for read in reads if (gone := _failed(read))),
        changed=_changed(reads),
        running=sum(r.row.state not in ("stopped", "unreadable") for r in reads),
        stopped=sum(r.row.state == "stopped" for r in reads),
        unreadable=sum(r.row.state == "unreadable" for r in reads),
        cut=tuple(cut),
        unanswered=unanswered,
        unchecked=tuple(unchecked),
    )
