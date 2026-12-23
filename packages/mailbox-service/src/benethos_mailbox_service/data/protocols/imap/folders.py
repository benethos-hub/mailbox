"""The folders of an IMAP session: listed, made, renamed and deleted with
their subscriptions, and their state without selecting them."""

from __future__ import annotations

import imaplib
import logging
from collections.abc import Callable
from functools import partial
from typing import TYPE_CHECKING, Any

from imapclient import imap_utf7

from ..transport import text
from .responses import atom, capabilities, quietly, translated, uidvalidity
from .values import FolderState, Namespace, RawFolder, command_folder

if TYPE_CHECKING:
    from .session import ImapSession

log = logging.getLogger(__name__)


class Folders:
    def __init__(self, session: ImapSession) -> None:
        self._session = session
        # The personal namespace, asked once per connection: the client
        # it was asked on, and the answer.
        self._namespace: tuple[Any, Namespace] | None = None

    def list_folders(self, subscriptions: bool = False) -> list[RawFolder]:
        """Every folder. With ``subscriptions`` also whether each one is
        subscribed, which costs one more command (LSUB)."""
        with translated():
            client = self._session.client()
            subscribed = (
                {name for _, _, name in _named(client, client.list_sub_folders)}
                if subscriptions
                else None
            )
            return [
                RawFolder(
                    name,
                    text(delimiter) if delimiter else None,
                    tuple(atom(flag) for flag in flags),
                    None if subscribed is None else name in subscribed,
                )
                for flags, delimiter, name in _named(client, client.list_folders)
            ]

    def folder_state(self, folder: str, modseq: bool = False) -> FolderState:
        """A folder's state without selecting it, with ``modseq`` also its
        HIGHESTMODSEQ."""
        folder = command_folder(folder)
        items = ["UIDVALIDITY", "UIDNEXT", "MESSAGES"]
        if modseq:
            items.append("HIGHESTMODSEQ")
        with translated():
            status = self._session.client().folder_status(folder, items)
        highest = status.get(b"HIGHESTMODSEQ")
        return FolderState(
            uidvalidity=uidvalidity(status),
            uidnext=int(status.get(b"UIDNEXT", 0)),
            messages=int(status.get(b"MESSAGES", 0)),
            highest_modseq=int(highest) if highest is not None else None,
        )

    def personal_namespace(self) -> Namespace:
        """Where top-level folders of the user go. Asked once per
        connection."""
        with translated():
            client = self._session.client()
            if self._namespace is not None and self._namespace[0] is client:
                return self._namespace[1]
            found = Namespace("", None)
            if "NAMESPACE" in capabilities(client):
                personal = client.namespace().personal
                if personal:
                    prefix, delimiter = personal[0]
                    found = Namespace(
                        text(prefix), text(delimiter) if delimiter else None
                    )
        self._namespace = (client, found)
        return found

    def create_folder(self, name: str) -> None:
        """Create and subscribe: mail clients such as Outlook list only
        subscribed folders."""
        name = command_folder(name)
        with translated():
            client = self._session.client()
            client.create_folder(name)
            client.subscribe_folder(name)

    def rename_folder(self, old: str, new: str) -> None:
        """Rename, and move the subscriptions along where the server has
        not done so itself: of the folder and of those below it, which
        RENAME moves as well (RFC 3501)."""
        old, new = command_folder(old), command_folder(new)
        with translated():
            client = self._session.client()
            subscribed = _subscribed_below(client, old)
            client.rename_folder(old, new)
            for name in subscribed:
                quietly(partial(client.subscribe_folder, new + name[len(old) :]))
                quietly(partial(client.unsubscribe_folder, name))

    def delete_folder(self, name: str) -> None:
        """Delete, and drop the subscription, which would otherwise stay."""
        name = command_folder(name)
        with translated():
            client = self._session.client()
            quietly(lambda: client.unsubscribe_folder(name))
            client.delete_folder(name)


def _named(
    client: Any, command: Callable[[], list[tuple[Any, Any, Any]]]
) -> list[tuple[Any, Any, str]]:
    """What a LIST or an LSUB answers, each name decoded here. A name that
    is no modified UTF-7, as of a program that wrote ``R&D`` as it is, or
    that stands for half a character is left out: the service could not
    open that folder, and the library fails the whole list for it."""
    client.folder_encode = False
    try:
        rows = command()
    finally:
        client.folder_encode = True
    found = []
    for flags, delimiter, raw in rows:
        name = _decoded(raw)
        if name is None:
            log.debug("a folder whose name cannot be read is left out")
        else:
            found.append((flags, delimiter, name))
    return found


def _decoded(raw: bytes | str) -> str | None:
    if isinstance(raw, str):
        return raw
    try:
        name = str(imap_utf7.decode(raw))
        name.encode("utf-8")
    except UnicodeError:
        return None
    return name


def _subscribed_below(client: Any, folder: str) -> list[str]:
    """The folder and the subscribed folders below it. Where LSUB fails,
    the folder alone."""
    pattern = imap_utf7.encode(folder + "*").decode("ascii")
    try:
        listed = _named(client, partial(client.list_sub_folders, "", pattern))
    except imaplib.IMAP4.error:
        return [folder]
    below = [
        name
        for _, delimiter, name in listed
        if delimiter and name.startswith(folder + text(delimiter))
    ]
    return [folder, *below]
