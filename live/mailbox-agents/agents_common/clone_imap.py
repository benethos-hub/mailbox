"""IMAP for ``clone.py``, on both of its ends: folder names in modified
UTF-7, the folders LIST names, and a source read over IMAP directly.

That source signs in with the mailbox's password and reads every folder
opened read-only with ``EXAMINE``, every message fetched with
``BODY.PEEK``, so not even a message's ``\\Seen`` changes there. It is
faster than a mailbox service, which reads a mailbox at the pace of its
provider, but the password could do more than read, where the token of
``clone_service`` cannot."""

from __future__ import annotations

import base64
import imaplib
import re
import ssl
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .clone_source import Found, RefusedError, Source, SourceFolder
from .stalwart import test_ca_context

IMAP_KEYS = ("IMAP_HOST", "IMAP_USER", "IMAP_PASSWORD")
IMAP_PORT = 993
BATCH = 200  # messages per FETCH of their flags and dates
KEPT_FLAGS = ("\\Seen", "\\Answered", "\\Flagged")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
# The roles of RFC 6154 by the flag of a folder, and the flags of a
# folder that cannot be opened, whose folders below are still listed.
ROLE_FLAGS = {
    "\\sent": "sent", "\\trash": "trash", "\\junk": "junk",
    "\\drafts": "drafts", "\\archive": "archive", "\\all": "all",
    "\\flagged": "flagged", "\\important": "important",
}  # fmt: skip
CLOSED = frozenset({"\\noselect", "\\nonexistent"})
# The same by name, for a server that names no role, in lower case.
NAMED_ROLES = {
    "sent": "sent", "sent items": "sent", "sent messages": "sent",
    "gesendet": "sent", "gesendete objekte": "sent",
    "gesendete elemente": "sent",
    "trash": "trash", "deleted items": "trash", "deleted messages": "trash",
    "papierkorb": "trash", "gelöscht": "trash", "gelöschte objekte": "trash",
    "gelöschte elemente": "trash",
    "spam": "junk", "junk": "junk", "junk e-mail": "junk",
    "drafts": "drafts", "entwürfe": "drafts",
    "archive": "archive", "archiv": "archive",
    "outbox": "outbox", "postausgang": "outbox",
}  # fmt: skip


def decoded(name: str) -> str:
    """A folder name of IMAP, modified UTF-7 (RFC 3501 5.1.3), as text."""

    def one(found: re.Match[str]) -> str:
        part = found.group(1)
        if not part:
            return "&"
        padded = part.replace(",", "/") + "=" * (-len(part) % 4)
        return base64.b64decode(padded).decode("utf-16-be")

    return re.sub(r"&([^-]*)-", one, name)


def encoded(text: str) -> str:
    """``text`` as a folder name of IMAP, in modified UTF-7."""
    out: list[str] = []
    wide: list[str] = []

    def flush() -> None:
        if wide:
            packed = base64.b64encode("".join(wide).encode("utf-16-be")).decode()
            out.append("&" + packed.rstrip("=").replace("/", ",") + "-")
            wide.clear()

    for char in text:
        if " " <= char <= "~":
            flush()
            out.append("&-" if char == "&" else char)
        else:
            wide.append(char)
    flush()
    return "".join(out)


def quoted(name: str) -> str:
    return '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass(frozen=True)
class Listed:
    """A folder LIST names: its flags in lower case, the delimiter of its
    levels, '' for none, and its name as the server writes it."""

    flags: frozenset[str]
    delimiter: str
    name: str


def listed(imap: imaplib.IMAP4) -> list[Listed]:
    """The folders LIST names."""
    status, lines = imap.list()
    if status != "OK":
        sys.exit("clone: LIST failed")
    found = []
    for line in lines:
        if isinstance(line, tuple):  # a name sent as a literal
            head, name = line[0].decode(), line[1].decode()
        elif line:
            head, name = line.decode(), ""
        else:
            continue
        parsed = re.match(r'\(([^)]*)\) ("(?:[^"\\]|\\.)*"|NIL) ?(.*)', head)
        if not parsed:
            continue
        delimiter = parsed.group(2).strip('"').replace("\\\\", "\\")
        if not name:
            name = parsed.group(3).strip()
            if name.startswith('"'):
                name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        flags = frozenset(flag.lower() for flag in parsed.group(1).split())
        found.append(Listed(flags, "" if delimiter == "NIL" else delimiter, name))
    return found


def personal_prefix(imap: imaplib.IMAP4) -> str:
    """The prefix of the personal namespace, such as ``INBOX.``, or ''."""
    try:
        status, data = imap.namespace()
    except imaplib.IMAP4.error:
        return ""
    found = re.match(rb'\(\("([^"]*)"', data[0] or b"") if status == "OK" else None
    return found.group(1).decode() if found else ""


def folder_of(
    entry: Listed,
    prefix: str,
    total: int | None,
    flagged: frozenset[str] = frozenset(),
) -> SourceFolder:
    """The folder ``entry``: its path of names without the personal
    prefix, a ``/`` inside a name written as ``-``, and its role by its
    flag, or else by its name. A name gives a role only to a folder at the
    top, and only one of the roles no folder of the listing carries by its
    flag, ``flagged``: ``Clients/Sent`` is a folder of its own."""
    if entry.name.upper() == "INBOX":
        return SourceFolder(entry.name, "INBOX", "inbox", total)
    inner = entry.name.removeprefix(prefix) if prefix else entry.name
    parts = [
        decoded(p)
        for p in (inner.split(entry.delimiter) if entry.delimiter else [inner])
    ]
    role = next((ROLE_FLAGS[f] for f in sorted(entry.flags) if f in ROLE_FLAGS), None)
    if role is None and len(parts) == 1:
        named = NAMED_ROLES.get(parts[0].lower())
        role = None if named in flagged else named
    path = "/".join(p.replace("/", "-") for p in parts)
    return SourceFolder(entry.name, path, role, total)


def since_day(since: date) -> str:
    """``since`` as a date of IMAP's SEARCH, such as ``01-Dec-2026``."""
    return f"{since.day:02d}-{MONTHS[since.month - 1]}-{since.year}"


def kept_flags(line: bytes) -> tuple[str, ...]:
    """The flags of :data:`KEPT_FLAGS` the FETCH answer ``line`` names."""
    found = re.search(rb"FLAGS \(([^)]*)\)", line)
    named = {f.lower() for f in found.group(1).decode().split()} if found else set()
    return tuple(flag for flag in KEPT_FLAGS if flag.lower() in named)


class ImapSource(Source):
    """A mailbox over IMAP, signed in, every folder opened read-only. A
    message's id is the UIDVALIDITY of its folder and its UID."""

    kind = "imap"

    def __init__(self, imap: imaplib.IMAP4) -> None:
        self.imap = imap
        self.opened: tuple[str, str] | None = None

    def examine(self, name: str) -> str | None:
        """The UIDVALIDITY of the folder ``name``, opened with ``EXAMINE``,
        None where it cannot be opened."""
        if self.opened and self.opened[0] == name:
            return self.opened[1]
        self.opened = None
        status, _ = self.imap.select(quoted(name), readonly=True)
        if status != "OK":
            return None
        _, data = self.imap.response("UIDVALIDITY")
        validity = data[0].decode() if data and isinstance(data[0], bytes) else ""
        self.opened = (name, validity)
        return validity

    def total(self, name: str) -> int | None:
        status, data = self.imap.status(quoted(name), "(MESSAGES)")
        parts = [p for d in data for p in (d if isinstance(d, tuple) else (d,))]
        text = b" ".join(p for p in parts if isinstance(p, bytes))
        found = re.search(rb"MESSAGES (\d+)", text) if status == "OK" else None
        return int(found.group(1)) if found else None

    def folders(self) -> list[SourceFolder]:
        prefix = personal_prefix(self.imap)
        entries = listed(self.imap)
        flagged = frozenset(
            ROLE_FLAGS[flag] for e in entries for flag in e.flags if flag in ROLE_FLAGS
        )
        found = [
            folder_of(entry, prefix, self.total(entry.name), flagged)
            for entry in entries
            if not entry.flags & CLOSED
        ]
        return sorted(found, key=lambda f: f.path.lower())

    def messages(self, folder: SourceFolder, since: date | None) -> Iterator[Found]:
        validity = self.examine(folder.id)
        if validity is None:
            return
        criteria = ("SINCE", since_day(since)) if since else ("ALL",)
        status, data = self.imap.uid("SEARCH", *criteria)
        uids = data[0].split() if status == "OK" and data and data[0] else []
        for start in range(0, len(uids), BATCH):
            batch = b",".join(uids[start : start + BATCH]).decode()
            status, data = self.imap.uid("FETCH", batch, "(UID FLAGS INTERNALDATE)")
            if status != "OK":
                raise RuntimeError("a FETCH of the source failed")
            for line in data:
                uid = (
                    re.search(rb"UID (\d+)", line) if isinstance(line, bytes) else None
                )
                if uid is None:
                    continue
                when = imaplib.Internaldate2tuple(line)
                received = time.mktime(when) if when else None
                message_id = f"{validity}:{uid.group(1).decode()}"
                yield Found(folder, message_id, received, kept_flags(line))

    def raw(self, found: Found) -> bytes | None:
        """None where the folder cannot be opened, its UIDs changed since
        the message was listed, or the message is gone."""
        validity, _, uid = found.id.partition(":")
        if self.examine(found.folder.id) != validity:
            return None
        status, data = self.imap.uid("FETCH", uid, "(BODY.PEEK[])")
        if status != "OK":
            return None
        return next((p[1] for p in data if isinstance(p, tuple)), None)

    def close(self) -> None:
        try:
            self.imap.logout()
        except (imaplib.IMAP4.error, OSError):
            # A connection that broke needs no logout.
            pass


def open_imap(path: Path, env: dict[str, str]) -> ImapSource:
    """The mailbox the settings ``env`` of ``path`` name, over IMAP with
    implicit TLS. ``IMAP_CA`` names a CA of its own, counted from the
    folder of ``path``, for a server with a local test CA."""
    missing = [key for key in IMAP_KEYS if not env.get(key)]
    if missing:
        sys.exit(f"clone: {path.name} lacks {', '.join(missing)}")
    ca = env.get("IMAP_CA")
    context = test_ca_context(path.parent / ca) if ca else ssl.create_default_context()
    imap = imaplib.IMAP4_SSL(
        env["IMAP_HOST"],
        int(env.get("IMAP_PORT") or IMAP_PORT),
        ssl_context=context,
        timeout=60,
    )
    try:
        imap.login(env["IMAP_USER"], env["IMAP_PASSWORD"])
    except imaplib.IMAP4.error as exc:
        imap.shutdown()
        raise RefusedError("the source refused the sign-in over IMAP") from exc
    return ImapSource(imap)
