"""Folders made, renamed and deleted, each a sequence under the lock.

A step the guard runs again learns that it is a retry: finding its work
done then counts as done."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from ....errors import (
    BadRequestError,
    NotSupportedError,
    ProviderError,
    ProviderUnavailableError,
    missing,
)
from ...models import Folder
from .. import rules
from . import mappers
from .mailbox import Mailbox, names


def create_folder(
    box: Mailbox, name: str, parent_id: str | None, retried: bool = False
) -> Folder:
    raws = box.session.folders.list_folders()
    full = full_name(box, raws, name, parent_id)
    if full in names(raws):
        if retried:
            return box.folder(full)  # the first try made it
        raise rules.folder_exists(name)
    if is_inbox(full):
        raise rules.folder_exists(name)
    with name_refused(), exists_as(name, alike=but_for_case(full, names(raws))):
        box.session.folders.create_folder(full)
    return box.folder(full)


def update_folder(
    box: Mailbox,
    folder_id: str,
    name: str,
    parent_id: str | None,
    retried: bool = False,
) -> Folder:
    raws = box.session.folders.list_folders()
    old = mappers.folder_name(folder_id)
    if old not in names(raws):
        new = full_name(box, raws, name, parent_id)
        if retried and new in names(raws):
            return box.folder(new)  # the first try renamed it
        raise missing("folder", folder_id)
    if parent_id == box.folder(old).parent_id:
        # Where it is: below a folder that holds no messages and is not
        # listed, it stays there.
        new = in_place(box, raws, old, name)
    else:
        new = full_name(box, raws, name, parent_id)
    if new == old:
        return box.folder(old)
    if new in names(raws) or is_inbox(new):
        raise rules.folder_exists(name)
    if new.startswith(old + (delimiter(box, raws) or "\0")):
        raise rules.into_itself()
    others = [listed for listed in names(raws) if listed != old]
    with name_refused(), exists_as(name, alike=but_for_case(new, others)):
        box.session.folders.rename_folder(old, new)
    return box.folder(new)


def delete_folder(box: Mailbox, folder_id: str, retried: bool = False) -> None:
    name = mappers.folder_name(folder_id)
    if name not in names(box.session.folders.list_folders()):
        if retried:
            return  # the first try deleted it
        raise missing("folder", folder_id)
    box.session.folders.delete_folder(name)


# The response code of a server that refuses a name as taken (RFC 5530).
ALREADY_EXISTS = "[ALREADYEXISTS]"


@contextmanager
def exists_as(name: str, alike: bool = False) -> Iterator[None]:
    """A refusal of the server that names the folder taken, answered as a
    name the adapter lists itself: for servers that compare more names
    without case than the inbox's. ``alike`` says that a listed folder of
    the same place has the name but for its case: a refusal is then the
    name taken, whatever the server's words or code. A dropped connection
    stays what it is."""
    try:
        yield
    except ProviderUnavailableError:
        raise
    except ProviderError as exc:
        if alike or ALREADY_EXISTS in exc.message.upper():
            raise rules.folder_exists(name) from exc
        raise


# A refusal as imapclient words it: "<command> failed: [CODE] text", the
# response code in brackets and optional (RFC 3501 7.1).
_REFUSAL = re.compile(r"\b[a-z]+ failed: (?:\[(?P<code>[A-Za-z0-9-]+)[\] ])?")
# The code of a server that cannot take a name as it is (RFC 5530).
CANNOT = "CANNOT"


@contextmanager
def name_refused() -> Iterator[None]:
    """A refusal of the server at CREATE or RENAME without a response
    code, or with ``[CANNOT]``, is the caller's to change: ``400``, with
    the server's words. A refusal with any other code stays the server's
    failure, ``502``, and a dropped connection stays what it is. Read by
    the code alone, never by the server's words."""
    try:
        yield
    except ProviderUnavailableError:
        raise
    except ProviderError as exc:
        found = _REFUSAL.search(exc.message)
        if found and (found["code"] or CANNOT).upper() == CANNOT:
            raise BadRequestError(exc.message) from exc
        raise


def but_for_case(full: str, listed: Iterable[str]) -> bool:
    """Whether ``listed`` holds the server's name ``full`` but for its case."""
    folded = full.casefold()
    return any(name.casefold() == folded for name in listed)


def is_inbox(full: str) -> bool:
    """Whether the server's name ``full`` is the inbox's, which IMAP reads
    in any case (RFC 3501): "Inbox" at the top is taken on every server."""
    return full.casefold() == mappers.INBOX.casefold()


def full_name(box: Mailbox, raws: list[Any], name: str, parent_id: str | None) -> str:
    """The server's name for ``name`` below ``parent_id``, or at the top
    of the user's personal namespace."""
    found = delimiter(box, raws)
    if found and found in name:
        raise BadRequestError(f"a folder name cannot contain {found!r}: use parent_id")
    if parent_id is None:
        return box.session.folders.personal_namespace().prefix + name
    parent = mappers.folder_name(parent_id)
    if parent not in names(raws):
        raise missing("folder", parent_id)
    if not found:
        raise NotSupportedError("the mail server has no folder hierarchy")
    return parent + found + name


def in_place(box: Mailbox, raws: list[Any], old: str, name: str) -> str:
    """The server's name for ``old`` renamed to ``name`` where it is."""
    found = delimiter(box, raws)
    if found and found in name:
        raise BadRequestError(f"a folder name cannot contain {found!r}: use parent_id")
    if found and found in old:
        return old.rsplit(found, 1)[0] + found + name
    return box.session.folders.personal_namespace().prefix + name


def delimiter(box: Mailbox, raws: list[Any]) -> str | None:
    found = next((raw.delimiter for raw in raws if raw.delimiter), None)
    return found or box.session.folders.personal_namespace().delimiter
