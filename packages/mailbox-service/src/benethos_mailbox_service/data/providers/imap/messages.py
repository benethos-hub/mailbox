"""Messages listed, read, stored and changed, each a sequence under the
lock. A change works one folder at a time: one SELECT, one STORE per set
of flag changes, one MOVE."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ....errors import (
    BadRequestError,
    MailboxServiceError,
    NotFoundError,
    missing,
    missing_message,
)
from ...mail import convert, parse
from ...models import (
    AttachmentContent,
    FolderRole,
    Message,
    MessageFilter,
    MessageSummary,
    MessageUpdate,
    Page,
)
from ...protocols import FetchedMessage, SearchCriteria
from .. import rules
from . import mappers
from .mailbox import Mailbox, names

# Messages whose headers or summaries one request fetches, so a long
# first sync never holds the connection for long.
HEADER_BATCH = 200

# --- listing and reading ----------------------------------------------------------


def list_messages(
    box: Mailbox,
    folder_id: str,
    limit: int,
    cursor: str | None,
    search: MessageFilter | None = None,
) -> Page[MessageSummary]:
    folder = mappers.folder_name(folder_id)
    start = mappers.parse_cursor(cursor) if cursor else None
    scope = rules.cursor_scope(folder_id, search)
    if start is not None and (start.folder, start.scope) != (folder, scope):
        raise rules.invalid_cursor()
    validity = box.session.select(folder)
    if start is not None and start.uidvalidity != validity:
        raise BadRequestError("the folder changed on the server: start again")
    before = start.before_uid if start is not None else None
    uids = box.session.messages.search(criteria(search or MessageFilter(), before))
    page = list(reversed(uids[-limit:]))
    messages = {
        int(m.uid): m for m in box.session.messages.fetch_headers(page) if m.uid
    }
    items = [
        mappers.summary(messages[uid], folder, validity, box.trust)
        for uid in page
        if uid in messages
    ]
    more = len(uids) > limit
    return Page[MessageSummary](
        items=items,
        next_cursor=(
            mappers.cursor(folder, validity, page[-1], scope) if more else None
        ),
    )


def authserv_ids(box: Mailbox, limit: int) -> list[list[str | None]]:
    """The receiving servers' names in the newest ``limit`` mails of the
    inbox, from their headers alone."""
    box.session.select(mappers.INBOX)
    uids = box.session.messages.search(SearchCriteria())
    newest = list(reversed(uids[-limit:]))
    return [convert.server_names(m) for m in box.session.messages.fetch_headers(newest)]


def summaries(
    box: Mailbox, folder: str, validity: int, by_uid: dict[int, str]
) -> dict[str, MessageSummary]:
    """The summaries of messages of one folder, by id. A renumbered
    folder holds none of them any more, and neither does one that is gone,
    renamed or deleted by another program: the caller finds them where the
    next sync pass puts them."""
    try:
        if box.session.select(folder) != validity:
            return {}
    except NotFoundError:
        return {}
    return {
        by_uid[int(m.uid)]: mappers.summary(m, folder, validity, box.trust)
        for m in box.session.messages.fetch_headers(sorted(by_uid))
        if m.uid and int(m.uid) in by_uid
    }


def select_message(box: Mailbox, message_id: str) -> mappers.Place:
    """Select the message's folder. Where the id points."""
    place = mappers.parse_message_id(message_id)
    if box.session.select(place.folder) != place.uidvalidity:
        raise missing_message(message_id)
    return place


def _fetch(box: Mailbox, message_id: str) -> tuple[Any, mappers.Place]:
    place = select_message(box, message_id)
    message = box.session.messages.fetch_message(place.uid)
    if message is None:
        raise missing_message(message_id)
    return message, place


def get_message(box: Mailbox, message_id: str) -> Message:
    message, place = _fetch(box, message_id)
    return mappers.message(message, place.folder, place.uidvalidity, box.trust)


def get_attachment(
    box: Mailbox, message_id: str, attachment_id: str
) -> AttachmentContent:
    message, _ = _fetch(box, message_id)
    return convert.attachment(message, attachment_id)


def get_raw(box: Mailbox, message_id: str) -> bytes:
    uid = select_message(box, message_id).uid
    raw = box.session.messages.fetch_raw(uid)
    if raw is None:
        raise missing_message(message_id)
    return raw


# --- storing ----------------------------------------------------------------------


def store_sent(box: Mailbox, raw: bytes) -> MessageSummary | None:
    """A read copy in the folder with the sent role, as mail clients do.
    None where the account has no such folder."""
    sent = box.role_folder(FolderRole.SENT)
    if sent is None:
        return None
    return append(box, sent, raw, ["\\Seen"])


def append(
    box: Mailbox, folder: str, raw: bytes, flags: list[str]
) -> MessageSummary | None:
    """Store ``raw`` in ``folder``. The stored message, found by its UID
    from APPENDUID or else by its Message-ID. None if neither finds it.

    A message with this Message-ID that the folder holds already is
    that stored message: the guard retries a step whose connection
    dropped, and the APPEND may have gone through before the drop."""
    header = parse.ParsedMessage(raw).message_id
    validity = box.session.select(folder)
    stored = box.session.messages.search_message_id(header) if header else []
    uid = stored[-1] if stored else box.session.messages.append(folder, raw, flags)
    if uid is None:
        validity = box.session.select(folder)
        matches = box.session.messages.search_message_id(header) if header else []
        uid = matches[-1] if matches else None
    found = box.session.messages.fetch_headers([uid]) if uid else []
    return mappers.summary(found[0], folder, validity, box.trust) if found else None


# --- changing, one folder at a time -----------------------------------------------


def update_in_folder(
    box: Mailbox,
    folder: str,
    validity: int,
    uids: list[int],
    changes: MessageUpdate,
    moving: dict[int, FetchedMessage],
) -> dict[int, MessageSummary | MailboxServiceError]:
    """One folder's share of an update: one SELECT, one STORE per set
    of flag changes, one MOVE. IMAP has no transaction over the flags and
    the folder: what can refuse is asked before the first STORE, and a
    move that fails after it says the flags are changed. ``moving`` keeps
    the messages a try hands to the MOVE: the next try, after a lost
    answer, finds those gone from here in the target."""
    found, permanent = open_writable(box, folder, validity, uids)
    results = _missing(uids, found)
    gone = {uid: moving[uid] for uid in results if uid in moving}
    if not found and not gone:
        return results
    target = _move_target(box, changes, folder)
    if target is not None and gone:
        results.update(_there(box, gone, folder, validity, target))
        if not found:
            return results
        box.session.select_writable(folder)
    if target is not None:
        box.session.messages.require_move()
    stored_any = _store(box, found, changes, permanent)
    if stored_any:
        stored = list(found)
        found = {int(m.uid): m for m in box.session.messages.fetch_headers(stored)}
        # Expunged by another client between the two fetches.
        results.update(_missing(stored, found))
    if target is None:
        results.update(
            {
                uid: mappers.summary(m, folder, validity, box.trust)
                for uid, m in found.items()
            }
        )
        return results
    moving.update(found)
    try:
        moved = _move(box, found, target)
    except MailboxServiceError as exc:
        if stored_any:
            raise exc.noting("the flags are changed, the folder is not") from None
        raise
    results.update(_named(box, found, moved, folder, validity, target))
    return results


def _there(
    box: Mailbox,
    gone: dict[int, FetchedMessage],
    folder: str,
    validity: int,
    target: str,
) -> dict[int, MessageSummary]:
    """Messages an earlier try moved, whose answer was lost."""
    return _named(box, gone, _found_in(box, gone, target, {}), folder, validity, target)


def _named(
    box: Mailbox,
    messages: dict[int, FetchedMessage],
    moved: dict[int, MessageSummary],
    folder: str,
    validity: int,
    target: str,
) -> dict[int, MessageSummary]:
    """What answers for messages now in ``target``: as found there, else as
    they were. The next sync follows one not found at once."""
    return {
        uid: moved.get(uid)
        or mappers.summary(message, folder, validity, box.trust).model_copy(
            update={"folder_ids": [mappers.folder_id(target)]}
        )
        for uid, message in messages.items()
    }


def _store(
    box: Mailbox,
    found: dict[int, Any],
    changes: MessageUpdate,
    permanent: frozenset[str] | None,
) -> bool:
    """The flag changes, one STORE per set of them. Each set is worked out
    before the first STORE, so a refused keyword changes nothing. Whether
    any was stored."""
    plans: dict[tuple[tuple[str, ...], tuple[str, ...]], list[int]] = {}
    for uid, message in found.items():
        add, remove = mappers.flag_changes(message.flags, changes, permanent)
        if add or remove:
            plans.setdefault((tuple(add), tuple(remove)), []).append(uid)
    for (to_add, to_remove), plan_uids in plans.items():
        box.session.messages.store_flags(plan_uids, list(to_add), list(to_remove))
    return bool(plans)


Deleted = dict[int, MessageSummary | None | MailboxServiceError]


def delete_in_folder(
    box: Mailbox, folder: str, validity: int, uids: list[int], retried: bool = False
) -> Deleted:
    """For good."""
    found, results = _to_delete(box, folder, validity, uids, retried)
    if found:
        box.session.messages.expunge(list(found))
        results.update({uid: None for uid in found})
    return results


def trash_in_folder(
    box: Mailbox, folder: str, validity: int, uids: list[int], retried: bool = False
) -> Deleted:
    """Into the trash."""
    found, results = _to_delete(box, folder, validity, uids, retried)
    if not found:
        return results
    trash = box.required_folder(FolderRole.TRASH)
    if trash == folder:
        raise rules.in_trash_already()
    moved = _move(box, found, trash)
    results.update({uid: moved.get(uid) for uid in found})
    return results


def _to_delete(
    box: Mailbox, folder: str, validity: int, uids: list[int], retried: bool
) -> tuple[dict[int, Any], Deleted]:
    """The messages still there, and what answers for the others."""
    found, _ = open_writable(box, folder, validity, uids)
    results: Deleted = dict(_missing(uids, found))
    if retried:
        # Gone from the folder: the first try deleted or moved them,
        # to a place this try cannot name.
        results = {uid: None for uid in results}
    return found, results


def open_writable(
    box: Mailbox, folder: str, validity: int, uids: list[int]
) -> tuple[dict[int, Any], frozenset[str] | None]:
    """Select a folder read-write and fetch the headers of ``uids``.
    None found when the folder was renumbered."""
    selected = box.session.select_writable(folder)
    if selected.uidvalidity != validity:
        return {}, selected.permanent_flags
    found = {int(m.uid): m for m in box.session.messages.fetch_headers(uids)}
    return found, selected.permanent_flags


def _move(
    box: Mailbox, found: dict[int, Any], target: str
) -> dict[int, MessageSummary]:
    """Move messages of the selected folder with one command. Their
    summaries in ``target``, for those found there at once."""
    new_uids = box.session.messages.move(list(found), target)
    return _found_in(box, found, target, new_uids)


def _found_in(
    box: Mailbox, found: dict[int, Any], target: str, new_uids: dict[int, int]
) -> dict[int, MessageSummary]:
    """The summaries of messages now in ``target``, by ``new_uids`` or else
    by their Message-ID."""
    target_validity = box.session.select(target)
    for uid, message in found.items():
        header = message.message_id
        if uid not in new_uids and header and _searchable(header):
            # No COPYUID: find it by its Message-ID, if that is unambiguous.
            matches = box.session.messages.search_message_id(header)
            if len(matches) == 1:
                new_uids[uid] = matches[0]
    fetched = {
        int(m.uid): m
        for m in box.session.messages.fetch_headers(list(new_uids.values()))
    }
    return {
        uid: mappers.summary(fetched[new], target, target_validity, box.trust)
        for uid, new in new_uids.items()
        if new in fetched
    }


def _move_target(box: Mailbox, changes: MessageUpdate, current: str) -> str | None:
    """The folder to move to, or None to stay."""
    wanted = rules.move_target(changes, labels=False)
    if wanted is None:
        return None
    if wanted == rules.ALL:
        raise rules.into_all()
    target = mappers.folder_name(wanted)
    if target == current:
        return None
    if target not in names(box.session.folders.list_folders()):
        raise missing("folder", wanted)
    return target


# --- ids --------------------------------------------------------------------------


@dataclass(frozen=True)
class ByFolder:
    """Message ids by folder and UIDVALIDITY, as UID -> id, and those that
    are no id of this adapter."""

    folders: dict[tuple[str, int], dict[int, str]]
    unknown: dict[str, NotFoundError]


def by_folder(message_ids: list[str]) -> ByFolder:
    found = ByFolder({}, {})
    for message_id in message_ids:
        try:
            place = mappers.parse_message_id(message_id)
        except NotFoundError as exc:
            found.unknown[message_id] = exc
            continue
        at = (place.folder, place.uidvalidity)
        found.folders.setdefault(at, {})[place.uid] = message_id
    return found


def _missing(
    uids: list[int], found: dict[int, Any]
) -> dict[int, MessageSummary | MailboxServiceError]:
    """``NotFoundError`` for every UID the folder no longer holds."""
    return {uid: missing_message() for uid in uids if uid not in found}


def criteria(search: MessageFilter, before_uid: int | None) -> SearchCriteria:
    """The API's filter as IMAP SEARCH keys."""
    return SearchCriteria(
        text=search.text,
        sender=search.sender,
        to=search.to,
        subject=search.subject,
        since=search.after,
        before=search.before,
        unread=search.unread,
        flagged=search.starred,
        mixed=search.has_attachments,
        before_uid=before_uid,
    )


def _searchable(header: str) -> bool:
    """Whether a SEARCH can carry the Message-ID: a sender may write any
    bytes there, and imaplib writes commands in printable ASCII. Without
    it the next sync follows the moved message."""
    return header.isascii() and header.isprintable()
