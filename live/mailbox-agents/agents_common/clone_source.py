"""Where a copy of ``clone.py`` comes from: an account of a mailbox
service, read through its REST API with a token whose user may only read
it. The folders of the account, those a copy takes, the messages of each
since a day, and a message as it came."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit

from common.envfile import read_env_file

from benethos_mailbox_client import ApiError, Folder, Page, SyncMailboxClient

from .settings import LOOPBACK

# The roles whose folders stay out, with the folders below them, unless
# a folder is chosen by name. ``all`` holds the mail of the other folders
# once more.
LEFT_OUT = frozenset({"trash", "junk", "drafts", "archive", "all"})
SOURCE_KEYS = ("SERVICE_URL", "SERVICE_TOKEN", "ACCOUNT_ID")
PAGE = 200
# Answers worth a second try: the service or the mail server busy or away.
AGAIN = frozenset({429, 500, 502, 503, 504})
TRIES = 4
T = TypeVar("T")


class RefusedError(Exception):
    """The source refused for good: no access, or a token that may do more
    than read."""


@dataclass(frozen=True)
class SourceFolder:
    """A folder of the source: its id, its path of names from the top, its
    role, how many messages it holds where the service says."""

    id: str
    path: str
    role: str | None
    total: int | None


@dataclass(frozen=True)
class Found:
    """A message of the source to copy: its folder, its id, when it came,
    and the flags of IMAP it keeps."""

    folder: SourceFolder
    id: str
    received: float | None
    flags: tuple[str, ...]


def open_source(path: Path) -> tuple[SyncMailboxClient, str]:
    """A client of the service ``path`` names, and the id of the account to
    copy. The token's user may read that account and do nothing else."""
    if not path.is_file():
        sys.exit(
            f"clone: write {path} first, with {', '.join(SOURCE_KEYS)}:"
            " a token of a user that may only read the account"
        )
    env = read_env_file(path)
    missing = [key for key in SOURCE_KEYS if not env.get(key)]
    if missing:
        sys.exit(f"clone: {path.name} lacks {', '.join(missing)}")
    url = env["SERVICE_URL"]
    client = SyncMailboxClient(
        base_url=url,
        token=env["SERVICE_TOKEN"],
        allow_http=urlsplit(url).hostname in LOOPBACK,
    )
    try:
        read_only(client, env["ACCOUNT_ID"])
    except BaseException:
        client.close()
        raise
    return client, env["ACCOUNT_ID"]


def read_only(client: SyncMailboxClient, account_id: str) -> None:
    """Stops unless the token reaches ``account_id`` with no right beyond
    ``mail.read`` and none of the service: the copy only reads, and a token
    that could do more is not handed to it."""
    me = client.get_me()
    account = next((a for a in me.accounts if a.id == account_id), None)
    if account is None:
        raise RefusedError("the token does not reach the account of the source")
    reading = set(client.list_permissions().groups.get("mail.read", ()))
    if me.operations or not account.operations <= reading:
        raise RefusedError(
            "the token may do more than read the source: give it a user"
            " with mail.read on that account alone"
        )


def paths(folders: Iterable[Folder]) -> dict[str, str]:
    """The path of each folder by its id: the names from the top, joined by
    ``/``, a ``/`` inside a name written as ``-``."""
    by_id = {folder.id: folder for folder in folders}
    found: dict[str, str] = {}

    def path(folder: Folder) -> str:
        if folder.id not in found:
            name = folder.name.replace("/", "-")
            parent = by_id.get(folder.parent_id or "")
            found[folder.id] = f"{path(parent)}/{name}" if parent else name
        return found[folder.id]

    for folder in by_id.values():
        path(folder)
    return found


def source_folders(folders: list[Folder]) -> list[SourceFolder]:
    """Every folder of the source, by its path."""
    named = paths(folders)
    return sorted(
        (SourceFolder(f.id, named[f.id], f.role, f.total) for f in folders),
        key=lambda f: f.path.lower(),
    )


def under(path: str, chosen: Iterable[str]) -> bool:
    """Whether ``path`` is one of ``chosen`` or lies below one, the case
    of the names aside."""
    path = path.lower()
    return any(path == c.lower() or path.startswith(c.lower() + "/") for c in chosen)


def chosen_folders(
    folders: list[SourceFolder], only: list[str], skip: list[str]
) -> list[SourceFolder]:
    """The folders a copy takes. Without ``only``: the inbox, sent mail and
    every folder without a role, but none at or below a folder of a role
    left out. With ``only``: the folders named and those below them. A
    folder at or below one of ``skip`` stays out either way."""
    if only:
        taken = [f for f in folders if under(f.path, only)]
    else:
        out = [f.path for f in folders if f.role in LEFT_OUT]
        taken = [
            f
            for f in folders
            if f.role in (None, "inbox", "sent") and not under(f.path, out)
        ]
    return [f for f in taken if not under(f.path, skip)]


def copy_path(folder: SourceFolder, sent: str) -> str:
    """Where ``folder`` lies in the copy: the inbox as ``INBOX``, sent mail
    in the copy's folder ``sent``, the others under their path."""
    if folder.role == "inbox":
        return "INBOX"
    if folder.role == "sent":
        return sent
    return folder.path


def patiently(call: Callable[[], T], tries: int = TRIES) -> T:
    """``call``, again after a pause while the service answers that it or
    the mail server is busy or away. The pause is the one the service names,
    or 5, 15 and 45 seconds."""
    for attempt in range(tries):
        try:
            return call()
        except ApiError as exc:
            if exc.status in (401, 403):
                raise RefusedError(
                    f"the source answered {exc.status} {exc.code}"
                ) from exc
            if exc.status not in AGAIN or attempt == tries - 1:
                raise
            time.sleep(exc.retry_after or 5 * 3**attempt)
    raise AssertionError("not reached")


def flags_of(unread: bool, starred: bool, keywords: Iterable[str]) -> tuple[str, ...]:
    """The flags of IMAP a copied message keeps: read, flagged, answered."""
    marks = {k.lower() for k in keywords}
    return tuple(
        flag
        for flag, kept in (
            ("\\Seen", not unread),
            ("\\Flagged", starred),
            ("\\Answered", "$answered" in marks),
        )
        if kept
    )


def list_page(
    client: SyncMailboxClient,
    account_id: str,
    folder: SourceFolder,
    after: str | None,
    cursor: str | None,
) -> Page:
    """One page of the messages of ``folder`` received since ``after``."""
    return client.list_messages(
        account_id, folder=folder.id, after=after, limit=PAGE, cursor=cursor
    )


def messages(
    client: SyncMailboxClient, account_id: str, folder: SourceFolder, since: date | None
) -> Iterator[Found]:
    """The messages of ``folder`` received since ``since``, or all."""
    after = since.isoformat() if since else None
    cursor: str | None = None
    while True:
        page = patiently(partial(list_page, client, account_id, folder, after, cursor))
        for item in page.items:
            when = item.received.timestamp() if item.received else None
            flags = flags_of(item.unread, item.starred, item.keywords)
            yield Found(folder, item.id, when, flags)
        cursor = page.next_cursor
        if not cursor:
            return


def raw(client: SyncMailboxClient, account_id: str, found: Found) -> bytes | None:
    """The message as it came, None where the service cannot give it: gone
    since it was listed, larger than the service reads, or a mail server
    that kept failing."""
    try:
        return patiently(lambda: client.get_message_raw(account_id, found.id))
    except ApiError:
        return None
