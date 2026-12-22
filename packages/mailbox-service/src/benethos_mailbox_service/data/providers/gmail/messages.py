"""Messages listed, read, changed and deleted. A change is one ``modify``
of a message's labels: flags, folders and keywords at once."""

from __future__ import annotations

from ....errors import (
    BadRequestError,
    MailboxServiceError,
    NotFoundError,
    ProviderError,
    missing,
    missing_message,
)
from ...mail import apart, convert
from ...models import (
    AttachmentContent,
    Message,
    MessageFilter,
    MessageSummary,
    MessageUpdate,
    Page,
)
from ...protocols import path_part
from .. import rules
from ..base import ThreadMessages
from . import keywords, mappers, reading
from .api import GmailApi
from .shapes import GmailMessage, GmailThread, Messages


async def list_messages(
    api: GmailApi,
    folder_id: str,
    limit: int,
    cursor: str | None,
    search: MessageFilter | None,
) -> Page[MessageSummary]:
    """Newest first."""
    await reading.require_folder(api, folder_id)
    scope = rules.cursor_scope(folder_id, search)
    params = [("maxResults", str(limit)), *reading.folder_params(folder_id)]
    if cursor:
        params.append(("pageToken", mappers.page_token(cursor, scope)))
    query = mappers.query(search)
    if query:
        params.append(("q", query))
    page = await api.read(Messages, "GET", "/messages", params=params)
    ids = [m.id for m in page.messages]
    found = await reading.summaries(api, ids)
    token = page.next_page_token
    return Page[MessageSummary](
        items=[found[i] for i in ids if i in found],
        next_cursor=mappers.cursor(scope, token) if token else None,
    )


async def thread_messages(api: GmailApi, thread_id: str, limit: int) -> ThreadMessages:
    """Gmail answers every message of a thread at once, in every label."""
    if not reading.is_id(thread_id):
        raise missing("thread", thread_id)
    params = reading.summary_params("messages")
    try:
        found = await api.read(
            GmailThread, "GET", f"/threads/{path_part(thread_id)}", params=params
        )
    except NotFoundError:
        raise missing("thread", thread_id) from None
    known = await reading.known(api)
    every = [mappers.summary(m, known) for m in found.messages]
    return ThreadMessages(every[-limit:], truncated=len(every) > limit)


async def get_message(api: GmailApi, message_id: str) -> Message:
    found = await _with_source(api, message_id)
    known = await reading.known(api)
    return await apart(
        reading.source(found), lambda raw: mappers.message(found, raw, known)
    )


async def get_raw(api: GmailApi, message_id: str) -> bytes:
    return reading.source(await _with_source(api, message_id))


async def get_attachment(
    api: GmailApi, message_id: str, attachment_id: str
) -> AttachmentContent:
    raw = await get_raw(api, message_id)
    return await apart(raw, lambda raw: convert.attachment_of(raw, attachment_id))


async def _with_source(api: GmailApi, message_id: str) -> GmailMessage:
    with reading.by_id(message_id):
        found = await reading.with_source(api, message_id)
    return found


# --- changing ---------------------------------------------------------------------


async def update_messages(
    api: GmailApi,
    message_ids: list[str],
    changes: MessageUpdate,
) -> dict[str, MessageSummary | MailboxServiceError]:
    failure: MailboxServiceError
    known = mappers.Known()
    if changes.changes_folders:
        rules.move_target(changes, labels=True)
        known = await reading.known(api)
        named = changes.named_folders()
        unknown = next(
            (t for t in sorted(named) if t not in known.folders | {mappers.ALL_MAIL}),
            None,
        )
        if unknown is not None:
            return dict.fromkeys(message_ids, missing("folder", unknown))
        if set(named) & mappers.NOT_TARGETS:
            failure = BadRequestError("gmail puts messages in sent and drafts itself")
            return dict.fromkeys(message_ids, failure)
    if changes.changes_keywords:
        try:
            await keywords.make_missing(api, changes)
            known = await reading.known(api)
        except MailboxServiceError as exc:
            return dict.fromkeys(message_ids, exc)
        held = {k.lower() for k in known.keywords.values()}
        if set(keywords.wanted(changes)) - held:
            failure = ProviderError("gmail lists no label for a keyword just made")
            return dict.fromkeys(message_ids, failure)
    reads = changes.changes_folders or changes.changes_keywords

    async def one(message_id: str) -> MessageSummary:
        current = await _labels(api, message_id) if reads else set()
        now = mappers.folder_ids(sorted(current), known.folders)
        after = changes.folders_after(now)
        if after == []:
            raise rules.no_folder_left()
        targets = set(after) if after is not None else None
        add, remove = _change(current, targets, known, changes)
        if add or remove:
            await _modify(api, message_id, add, remove)
        return await _summary(api, message_id)

    return await rules.per_id(message_ids, one)


def _change(
    current: set[str],
    targets: set[str] | None,
    known: mappers.Known,
    changes: MessageUpdate,
) -> tuple[list[str], list[str]]:
    """The labels to add and to take off: the folders become exactly
    ``targets``, the flags and the keywords as asked. A label that is no
    folder, a keyword's among them, stays through a move."""
    add: set[str] = set()
    remove: set[str] = set()
    if targets is not None:
        folders = (known.folders | mappers.OUTSIDE_ALL) - mappers.NOT_TARGETS
        wanted = targets - {mappers.ALL_MAIL}
        add |= wanted - current
        remove |= (current & folders) - wanted
    has = {i: known.keywords[i] for i in current if i in known.keywords}
    after = changes.keywords_after(has.values())
    if after is not None:
        by_keyword = {k.lower(): i for i, k in known.keywords.items()}
        kept = {k.lower() for k in has.values()}
        add |= {by_keyword[k] for k in after if k not in kept and k in by_keyword}
        remove |= {i for i, k in has.items() if k.lower() not in after}
    for flag, label in (
        (changes.unread, mappers.UNREAD),
        (changes.starred, mappers.STARRED),
    ):
        if flag is not None:
            (add if flag else remove).add(label)
    return sorted(add), sorted(remove)


async def _labels(api: GmailApi, message_id: str) -> set[str]:
    with reading.by_id(message_id):
        found = await reading.get(api, message_id, {"format": "minimal"})
    return set(found.label_ids)


async def _modify(
    api: GmailApi, message_id: str, add: list[str], remove: list[str]
) -> None:
    with reading.by_id(message_id):
        await api.call(
            "POST",
            f"/messages/{path_part(message_id)}/modify",
            json_body={"addLabelIds": add, "removeLabelIds": remove},
        )


async def _summary(api: GmailApi, message_id: str) -> MessageSummary:
    found = await reading.summary(api, message_id)
    if found is None:
        raise missing_message(message_id)
    return found


async def delete_messages(
    api: GmailApi, message_ids: list[str], permanent: bool
) -> dict[str, MessageSummary | None | MailboxServiceError]:
    async def for_good(message_id: str) -> MessageSummary | None:
        with reading.by_id(message_id):
            await api.call("DELETE", f"/messages/{path_part(message_id)}")
        return None

    async def to_trash(message_id: str) -> MessageSummary | None:
        if mappers.TRASH in await _labels(api, message_id):
            raise rules.in_trash_already()
        with reading.by_id(message_id):
            await api.call("POST", f"/messages/{path_part(message_id)}/trash")
        return await reading.summary(api, message_id)

    one = for_good if permanent else to_trash
    return dict(await rules.per_id(message_ids, one))
