"""What one pass of the sync finds, as values and pure functions: the
folders' contents against the index, the moves among them, what the
index becomes, what the change feed hears of it, and the counts for the
log."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from ...common.clock import iso, parse_iso
from ...data.mail import ThreadHeaders
from ...data.providers import FolderChanges
from ...data.storage import IndexChanges, IndexEntry, ThreadChain
from ..changes import (
    MailboxChange,
    MessagesCreated,
    MessagesDeleted,
    MessagesUpdated,
)

# The bytes of a header the index keeps as it is. PostgreSQL takes some
# 2,700 in an index with the account beside them, and RFC 5322 lets no
# line pass 998 characters.
LONGEST_HEADER = 900


def indexed(header: str | None) -> str | None:
    """A ``Message-ID`` as the index keeps it. The sender writes it, and
    the index of a database holds neither a NUL nor thousands of bytes:
    the digest stands for such a one, the same for every mail that names
    it, so a thread stays whole."""
    if header is None:
        return None
    written = header.encode("utf-8", "surrogatepass")
    # A lone surrogate, which no store can write, is a byte string of its
    # own here and no UTF-8.
    plain = written == header.encode("utf-8", "replace")
    if plain and len(written) <= LONGEST_HEADER and b"\x00" not in written:
        return header
    return f"sha256:{hashlib.sha256(written).hexdigest()}"


def message_id_of(headers: dict[str, ThreadHeaders], native: str) -> str | None:
    """The ``Message-ID`` among the headers read for a provider id, as the
    index keeps it, if any."""
    found = headers.get(native)
    return indexed(found.message_id) if found is not None else None


# How much earlier than the last pass a message may have come and still be
# new: the provider stamps it by its own clock, Graph to the second, and
# the pass is stamped by ours. One that came shortly before a pass and
# changes right after it is told as created twice, which the change feed
# allows (CONCEPT 6.5). One told as changed only would never be new.
OVERLAP = timedelta(minutes=2)


@dataclass(frozen=True)
class Seen:
    """What a pass found in the changed folders: the index entries there,
    the folder each provider id is in now, and the headers read."""

    entries: list[IndexEntry]
    present: dict[str, str]
    headers: dict[str, ThreadHeaders]

    def message_id(self, native: str) -> str | None:
        """The ``Message-ID`` read for a provider id, if any."""
        return message_id_of(self.headers, native)

    @property
    def arrived(self) -> list[str]:
        indexed = {e.native_id for e in self.entries}
        return [n for n in self.present if n not in indexed]

    @property
    def left(self) -> list[IndexEntry]:
        return [e for e in self.entries if e.native_id not in self.present]

    @property
    def stayed(self) -> dict[str, IndexEntry]:
        """By provider id, the entries still in the folder the index says."""
        return {
            e.native_id: e
            for e in self.entries
            if self.present.get(e.native_id) == e.folder_id
        }


@dataclass(frozen=True)
class Counts:
    """What one pass found, for the log."""

    folders: int
    created: int = 0
    updated: int = 0
    deleted: int = 0


@dataclass(frozen=True)
class DeltaState:
    """A folder's state as the index keeps it for a provider that tells
    what changed: the provider's token, and when it was handed out."""

    token: str
    at: datetime

    def stored(self) -> str:
        return json.dumps({"token": self.token, "at": iso(self.at)})


def delta_state(stored: str | None) -> DeltaState | None:
    """A folder's stored delta state, None for a state of another kind or
    none at all."""
    if stored is None:
        return None
    try:
        value = json.loads(stored)
        at = parse_iso(str(value["at"]))
    except (ValueError, TypeError, KeyError):
        return None
    return None if at is None else DeltaState(str(value["token"]), at)


@dataclass
class DeltaPass:
    """What the folders of one delta pass told, folder by folder, and what
    was created, updated and deleted by it."""

    seen: dict[str, datetime | None] = field(default_factory=dict)  # -> created
    since: dict[str, datetime] = field(default_factory=dict)
    removed: set[str] = field(default_factory=set)
    where: dict[str, str] = field(default_factory=dict)  # -> its folder now
    # -> the folder it left. Empty where several folders say so: a provider
    # that cannot tell where a deleted message was (JMAP) reports it
    # removed from each.
    gone_from: dict[str, str] = field(default_factory=dict)
    known: set[str] = field(default_factory=set)  # listed, not reported

    def add(
        self,
        folder_id: str,
        found: FolderChanges,
        last: DeltaState | None,
        expired: datetime | None,
    ) -> None:
        """One folder's changes since ``last``. Without it, the folder is
        listed whole: known before, or new in a folder asked for the first
        time. After a forgotten token (``expired``), what came since then
        is new. A folder that names no time of a message, and one read a
        second time in the pass, take nothing back of what was told."""
        for message in found.changed:
            self.where[message.id] = folder_id
            at = message.created
            if last is not None:
                known = self.seen.get(message.id)
                self.seen[message.id] = at if at is not None else known
                self.since.setdefault(message.id, last.at)
            elif expired is not None and at is not None and at >= expired:
                self.seen[message.id] = at
                self.since.setdefault(message.id, expired)
            else:
                self.known.add(message.id)
        if last is None:
            return
        self.removed |= set(found.removed)
        for message_id in found.removed:
            was = self.gone_from.setdefault(message_id, folder_id)
            if was != folder_id:
                self.gone_from[message_id] = ""

    def outcome(self) -> tuple[list[str], list[str], list[str]]:
        """Created, updated and deleted. Created: arrived since the last
        pass, also where it was moved since. Deleted: removed and seen
        nowhere. Moved: removed here, seen there."""
        created = [
            i
            for i, at in self.seen.items()
            if at is not None and at >= self.since[i] - OVERLAP
        ]
        new = set(created)
        updated = [i for i in self.seen if i not in new]
        updated += sorted((self.removed & self.known) - set(self.seen))
        return created, updated, sorted(self.gone)

    @property
    def gone(self) -> set[str]:
        """What left a folder and was seen in no other so far."""
        return self.removed - set(self.seen) - self.known


def moves(seen: Seen) -> dict[IndexEntry, str]:
    """Which message that left is which one that arrived: same
    ``Message-ID``, and exactly one on each side."""
    gone: dict[str, list[IndexEntry]] = {}
    for entry in seen.left:
        if entry.header:
            gone.setdefault(entry.header, []).append(entry)
    came: dict[str, list[str]] = {}
    for native in seen.arrived:
        header = seen.message_id(native)
        if header:
            came.setdefault(header, []).append(native)
    return {
        olds[0]: came[header][0]
        for header, olds in gone.items()
        if len(olds) == 1 and len(came.get(header, [])) == 1
    }


def index_changes(
    states: dict[str, str],
    seen: Seen,
    moved: dict[IndexEntry, str],
    new_id: Callable[[], str],
) -> IndexChanges:
    """The index after a pass: headers read now, moves under their old
    ids, what left removed, what arrived added under a new id."""
    present = seen.present
    changes = IndexChanges(states=states)
    for entry in seen.entries:
        header = seen.message_id(entry.native_id)
        if entry.native_id in present and entry.header is None and header:
            changes.updated.append(replace(entry, header=header))
    for old, native in moved.items():
        changes.updated.append(
            replace(old, native_id=native, folder_id=present[native])
        )
    taken = set(moved.values())
    changes.removed = [e.id for e in seen.left if e not in moved]
    changes.added = [
        IndexEntry(new_id(), n, present[n], seen.message_id(n))
        for n in seen.arrived
        if n not in taken
    ]
    return changes


def chain(message_id: str, headers: ThreadHeaders, references: int) -> ThreadChain:
    """The headers that tie a message to its conversation: its own
    ``Message-ID``, the last ``references`` of its ``References`` and the
    one it answers, each as the index keeps it."""
    kept = headers.references[-references:] if references > 0 else ()
    named = map(indexed, (headers.message_id, *kept, headers.in_reply_to))
    return ThreadChain(message_id, tuple(dict.fromkeys(h for h in named if h)))


@dataclass(frozen=True)
class Report:
    """What a pass tells the change feed, and its counts for the log."""

    changes: list[MailboxChange]
    counts: Counts


def report(
    account_id: str,
    seen: Seen,
    moved: dict[IndexEntry, str],
    changes: IndexChanges,
    flagged: list[str],
    folders: int,
) -> Report:
    """The changes of a pass, as the change feed hears of them."""
    present = seen.present
    # A message renumbered in its folder (a new UIDVALIDITY) did not
    # change for the caller. One that went to another folder did.
    elsewhere = [e.id for e, n in moved.items() if present[n] != e.folder_id]
    now_in = {e.id: present[n] for e, n in moved.items()}
    now_in.update((e.id, e.folder_id) for e in seen.stayed.values())
    told: list[MailboxChange] = [
        MessagesCreated(
            account_id,
            [e.id for e in changes.added],
            {e.id: e.folder_id for e in changes.added},
        ),
        MessagesUpdated(account_id, elsewhere + flagged, now_in),
        MessagesDeleted(
            account_id,
            changes.removed,
            {e.id: e.folder_id for e in seen.left if e not in moved},
        ),
    ]
    counts = Counts(
        folders, len(changes.added), len(elsewhere + flagged), len(changes.removed)
    )
    return Report(told, counts)
