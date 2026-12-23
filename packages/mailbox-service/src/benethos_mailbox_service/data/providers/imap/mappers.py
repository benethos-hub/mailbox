"""IMAP data to the neutral model: ids, folders and flags. Pure functions,
testable offline. What the message itself says comes from ``data.mail.convert``.

Works on the parsed messages ``data.mail.parse`` hands out, read by
attribute (``uid``, ``flags``, ``date``, ...), without any library of its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ....common import opaque
from ....errors import (
    NotSupportedError,
    missing,
    missing_message,
)
from ...mail import authentication, convert, parse
from ...models import (
    Folder,
    FolderRole,
    Mark,
    Message,
    MessageSummary,
    MessageUpdate,
    as_keyword,
)
from ...protocols import FetchedMessage, RawFolder
from .. import rules

INBOX = "INBOX"

# What no folder name on a server holds, the control characters below
# U+0080, which ``FOLDER_NAME_PATTERN`` refuses as well. Only a forged
# id carries one.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")

# RFC 6154 special-use flags.
SPECIAL_USE: dict[str, FolderRole] = {
    "\\sent": FolderRole.SENT,
    "\\drafts": FolderRole.DRAFTS,
    "\\trash": FolderRole.TRASH,
    "\\junk": FolderRole.JUNK,
    "\\archive": FolderRole.ARCHIVE,
    "\\all": FolderRole.ALL,
}

_NOT_SELECTABLE = {"\\noselect", "\\nonexistent"}

# Special folders of servers that announce no SPECIAL-USE, by the name the
# mailbox language gives them. Compared case-insensitively with the last
# segment of the folder name. Only used for a role no flag has claimed.
LOCALISED_NAMES: dict[FolderRole, tuple[str, ...]] = {
    FolderRole.SENT: (
        "sent",
        "sent items",
        "sent messages",
        "sent mail",
        "gesendet",
        "gesendete elemente",
        "gesendete objekte",
        "gesendete nachrichten",
    ),
    FolderRole.DRAFTS: ("drafts", "draft", "entwürfe", "entwurf"),
    FolderRole.TRASH: (
        "trash",
        "deleted items",
        "deleted messages",
        "bin",
        "papierkorb",
        "gelöschte elemente",
        "gelöschte objekte",
    ),
    FolderRole.JUNK: (
        "junk",
        "spam",
        "junk e-mail",
        "junk-e-mail",
        "spamverdacht",
        "unerwünscht",
    ),
    FolderRole.ARCHIVE: ("archive", "archiv"),
}


# --- opaque ids ---------------------------------------------------------------


@dataclass(frozen=True)
class Place:
    """Where a message id points: a folder, its UIDVALIDITY and the UID."""

    folder: str
    uidvalidity: int
    uid: int


@dataclass(frozen=True)
class Cursor:
    """Where the next page starts: below ``before_uid`` in a folder, as
    long as it keeps its UIDVALIDITY. ``scope``: the list it belongs to
    (``rules.cursor_scope``)."""

    folder: str
    uidvalidity: int
    before_uid: int
    scope: str


def folder_id(name: str) -> str:
    return opaque.encode("f_", [name])


def _named(parts: list[Any] | None) -> list[Any] | None:
    """``parts`` of an id whose first part is a folder name, None where it
    holds a character no server's folder does."""
    if parts is None or _CONTROL.search(parts[0]):
        return None
    return parts


def folder_name(value: str) -> str:
    parts = _named(opaque.fields("f_", value, str))
    if parts is None:
        raise missing("folder", value)
    return str(parts[0])


def message_id(folder: str, uidvalidity: int, uid: int) -> str:
    return opaque.encode("m_", [folder, uidvalidity, uid])


def parse_message_id(value: str) -> Place:
    parts = _named(opaque.fields("m_", value, str, int, int))
    if parts is None:
        raise missing_message(value)
    return Place(*parts)


def cursor(folder: str, uidvalidity: int, before_uid: int, scope: str) -> str:
    return opaque.encode("c_", [folder, uidvalidity, before_uid, scope])


def parse_cursor(value: str) -> Cursor:
    parts = _named(opaque.fields("c_", value, str, int, int, str))
    if parts is None:
        raise rules.invalid_cursor()
    return Cursor(*parts)


# --- folders ------------------------------------------------------------------


def folders(raws: list[RawFolder], prefix: str = "") -> list[Folder]:
    """Every selectable folder, with roles from flags first, then from the
    localised names for roles no flag claimed. ``prefix``: that of the
    user's personal namespace, such as ``INBOX.``."""
    found = [f for f in (folder(raw, prefix) for raw in raws) if f is not None]
    found = _below_listed(found, raws, prefix)
    claimed = {f.role for f in found if f.role is not None}
    names = {f.id: f.name.casefold() for f in found}
    result = []
    for one in found:
        if one.role is None:
            for role, candidates in LOCALISED_NAMES.items():
                if role not in claimed and names[one.id] in candidates:
                    one = one.model_copy(update={"role": role})
                    claimed.add(role)
                    break
        result.append(one)
    return result


def _below_listed(
    found: list[Folder], raws: list[RawFolder], prefix: str
) -> list[Folder]:
    """Each folder below the nearest one listed. A folder that holds no
    messages (``\\Noselect``) is not listed, so its subfolders go to the
    one above it, or to the top."""
    listed = {f.id for f in found}
    marks = {folder_id(raw.name): raw.delimiter for raw in raws}
    result = []
    for one in found:
        parent = one.parent_id
        mark = marks.get(one.id)
        while parent is not None and parent not in listed:
            name = folder_name(parent)
            above = name.rsplit(mark, 1)[0] if mark and mark in name else None
            top = above is None or above + (mark or "") == prefix
            parent = None if top or above is None else folder_id(above)
        if parent != one.parent_id:
            one = one.model_copy(update={"parent_id": parent})
        result.append(one)
    return result


def folder(raw: RawFolder, prefix: str = "") -> Folder | None:
    """A folder, or ``None`` for one that cannot hold messages. A folder
    right below ``prefix``, the personal namespace, is at the top, as mail
    clients show it: on a server with ``INBOX.`` the folder ``INBOX.Sent``
    is no subfolder of the inbox."""
    flags = {flag.lower() for flag in raw.flags}
    if flags & _NOT_SELECTABLE:
        return None
    parent = None
    if raw.delimiter and raw.delimiter in raw.name:
        above = raw.name.rsplit(raw.delimiter, 1)[0]
        if above + raw.delimiter != prefix:
            parent = folder_id(above)
    display = raw.name.rsplit(raw.delimiter, 1)[-1] if raw.delimiter else raw.name
    return Folder(
        id=folder_id(raw.name),
        name=display,
        role=role_of(raw.name, flags),
        parent_id=parent,
        subscribed=raw.subscribed,
    )


def role_of(name: str, flags: set[str]) -> FolderRole | None:
    if name.upper() == INBOX:
        return FolderRole.INBOX
    for flag in flags:
        if flag in SPECIAL_USE:
            return SPECIAL_USE[flag]
    return None


# --- messages -----------------------------------------------------------------


def summary(
    msg: FetchedMessage,
    folder: str,
    uidvalidity: int,
    trust: authentication.Trust | None,
) -> MessageSummary:
    """``trust``: the account's receiving server, for the sender check."""
    fields = {
        **convert.summary_fields(msg, trust),
        **_imap_fields(msg, folder, uidvalidity),
    }
    if msg.parts is not None:
        # Counted as in a whole message, from what BODYSTRUCTURE says.
        fields["has_attachments"] = parse.has_attachments(msg.parts)
    return MessageSummary.model_validate(fields)


def message(
    msg: FetchedMessage,
    folder: str,
    uidvalidity: int,
    trust: authentication.Trust | None,
) -> Message:
    return Message.model_validate(
        {
            **convert.summary_fields(msg, trust),
            **_imap_fields(msg, folder, uidvalidity),
            **convert.message_fields(msg),
        }
    )


def _imap_fields(msg: FetchedMessage, folder: str, uidvalidity: int) -> dict[str, Any]:
    """What only IMAP knows of a message: its id, folder and flags."""
    flags = {flag.lower() for flag in msg.flags}
    return {
        "id": message_id(folder, uidvalidity, int(msg.uid)),
        "folder_ids": [folder_id(folder)],
        "unread": "\\seen" not in flags,
        "starred": "\\flagged" in flags,
        "keywords": keywords(msg.flags),
        "received": msg.internal_date,
    }


# IMAP flags that are keywords in the API, and back (JMAP, RFC 8621).
_SYSTEM_KEYWORDS = {"\\answered": "$answered", "\\draft": "$draft"}
# unread, starred and deletion have their own fields and operations.
_NOT_KEYWORDS = {"\\seen", "\\flagged", "\\deleted", "\\recent"}
# The spelling IMAP servers and clients use for the common keywords.
_IMAP_SPELLING = {
    "$answered": "\\Answered",
    "$draft": "\\Draft",
    "$forwarded": "$Forwarded",
    "$junk": "$Junk",
    "$notjunk": "$NotJunk",
    "$mdnsent": "$MDNSent",
    "$phishing": "$Phishing",
}


def keywords(flags: Any) -> list[str]:
    """The API's keywords of a message's IMAP flags, sorted without case:
    the marks as RFC 8621 spells them, the others as the server does."""
    found: dict[str, str] = {}
    for flag in flags:
        text = str(flag)
        lowered = text.lower()
        if lowered in _NOT_KEYWORDS:
            continue
        if lowered in _SYSTEM_KEYWORDS:
            keyword: str | None = _SYSTEM_KEYWORDS[lowered]
        elif lowered.startswith("\\"):
            continue
        else:
            keyword = as_keyword(text)
        if keyword is not None:
            found.setdefault(keyword.lower(), keyword)
    return sorted(found.values(), key=str.lower)


def imap_flag(keyword: str) -> str:
    """The IMAP flag of an API keyword."""
    lowered = keyword.lower()
    return _IMAP_SPELLING.get(lowered, keyword)


def keywords_kept(permanent: frozenset[str] | None) -> bool:
    """Whether the server keeps keywords of its users' own."""
    return permanent is None or "\\*" in permanent


def marks_kept(permanent: frozenset[str] | None) -> set[Mark]:
    """The marks the server keeps."""
    return {mark for mark in Mark if _kept([imap_flag(mark)], permanent)}


def _kept(flags: list[str], permanent: frozenset[str] | None) -> bool:
    """Whether the server keeps these flags: it said so with ``\\*``, it
    lists the flag itself, or it sent no PERMANENTFLAGS at all, which
    means every flag is permanent (RFC 3501). An empty list of them keeps
    none, those of the system included."""
    if permanent is None or "\\*" in permanent:
        return True
    if not permanent:
        return not flags
    listed = {f.lower() for f in permanent}
    return all(f.startswith("\\") or f.lower() in listed for f in flags)


def flag_changes(
    current: Any, changes: MessageUpdate, permanent: frozenset[str] | None
) -> tuple[list[str], list[str]]:
    """The IMAP flags to add and to remove for ``changes``, given the
    message's ``current`` flags and what the server keeps (``permanent``)."""
    add: list[str] = []
    remove: list[str] = []
    if changes.unread is not None:
        (remove if changes.unread else add).append("\\Seen")
    if changes.starred is not None:
        (add if changes.starred else remove).append("\\Flagged")
    # Each keyword the message has, by its lower case, with the flag as
    # the server spells it.
    present: dict[str, str] = {}
    for flag in current:
        for keyword in keywords([flag]):
            present[keyword.lower()] = str(flag)
    after = changes.keywords_after(keywords(current))
    if after is not None:
        rules.atoms_only(changes)
        new = [imap_flag(k) for lower, k in after.items() if lower not in present]
        if not _kept(new, permanent):
            raise NotSupportedError("the mail server keeps no new keywords")
        add += new
        remove += [flag for lower, flag in present.items() if lower not in after]
    return add, remove
