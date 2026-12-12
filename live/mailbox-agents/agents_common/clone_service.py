"""A source of ``clone.py`` read through a mailbox service: an account of
the service, read through its REST API with a token whose user may only
read it, each message as it came with ``GET .../raw``. So every provider
the service connects can be a source, and the token cannot change it."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Iterable, Iterator
from datetime import date
from functools import partial
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit

from benethos_mailbox_client import ApiError, Folder, Page, SyncMailboxClient

from .clone_source import Found, RefusedError, Source, SourceFolder
from .settings import LOOPBACK

SERVICE_KEYS = ("SERVICE_URL", "SERVICE_TOKEN", "ACCOUNT_ID")
PAGE = 200
# Answers worth a second try: the service or the mail server busy or away.
AGAIN = frozenset({429, 500, 502, 503, 504})
TRIES = 4
T = TypeVar("T")


def read_only(client: SyncMailboxClient, account_id: str) -> None:
    """Stops unless the token reaches ``account_id`` alone, with no right
    beyond ``mail.read`` and none of the service: the copy only reads, and
    a token that could do more, or reach another account, is not handed to
    it."""
    me = client.get_me()
    account = next((a for a in me.accounts if a.id == account_id), None)
    if account is None:
        raise RefusedError("the token does not reach the account of the source")
    reading = set(client.list_permissions().groups.get("mail.read", ()))
    if me.operations or len(me.accounts) > 1 or not account.operations <= reading:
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
    """Every folder of the account, by its path."""
    named = paths(folders)
    return sorted(
        (SourceFolder(f.id, named[f.id], f.role, f.total) for f in folders),
        key=lambda f: f.path.lower(),
    )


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


class ServiceSource(Source):
    """An account of a mailbox service, through a client of its API."""

    kind = "service"

    def __init__(self, client: SyncMailboxClient, account_id: str) -> None:
        self.client = client
        self.account_id = account_id

    def folders(self) -> list[SourceFolder]:
        return source_folders(
            patiently(lambda: self.client.list_folders(self.account_id))
        )

    def messages(self, folder: SourceFolder, since: date | None) -> Iterator[Found]:
        after = since.isoformat() if since else None
        cursor: str | None = None
        while True:
            page = patiently(
                partial(list_page, self.client, self.account_id, folder, after, cursor)
            )
            for item in page.items:
                when = item.received.timestamp() if item.received else None
                flags = flags_of(item.unread, item.starred, item.keywords)
                yield Found(folder, item.id, when, flags)
            cursor = page.next_cursor
            if not cursor:
                return

    def raw(self, found: Found) -> bytes | None:
        """None where the service cannot give it: gone since it was listed,
        larger than the service reads, or a mail server that kept failing."""
        try:
            return patiently(
                lambda: self.client.get_message_raw(self.account_id, found.id)
            )
        except ApiError:
            return None

    def close(self) -> None:
        self.client.close()


def open_service(path: Path, env: dict[str, str]) -> ServiceSource:
    """The account the settings ``env`` of ``path`` name, through a token
    whose user may read that account and do nothing else."""
    missing = [key for key in SERVICE_KEYS if not env.get(key)]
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
    return ServiceSource(client, env["ACCOUNT_ID"])
