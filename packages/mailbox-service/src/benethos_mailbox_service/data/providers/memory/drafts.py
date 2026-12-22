"""Drafts of the in-memory mailbox, and sending: what was sent is kept in
``outbox``, its copy in the sent folder."""

from __future__ import annotations

from typing import Any

from ....errors import missing
from ...mail import convert, parse
from ...models import FolderRole, Mark, Message, MessageSummary, Page, SentMessage
from . import messages
from .store import Store, role_folder


def send(store: Store, raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
    store.outbox.append((sender, list(recipients), raw))
    return SentMessage(sent_copy=keep_sent(store, raw))


def find_sent(store: Store, message_id_header: str) -> bool:
    sent = {f.id for f in store.folders if f.role is FolderRole.SENT}
    return any(
        m.message_id_header == message_id_header and sent & set(m.folder_ids)
        for m in store.messages
    )


def keep_sent(store: Store, raw: bytes) -> MessageSummary | None:
    """A copy in the sent folder, the one there is with its Message-ID."""
    sent = next((f.id for f in store.folders if f.role is FolderRole.SENT), None)
    if sent is None:
        return None
    parsed = parse.ParsedMessage(raw)
    found = next(
        (
            m
            for m in store.messages
            if sent in m.folder_ids
            and parsed.message_id
            and m.message_id_header == parsed.message_id
        ),
        None,
    )
    if found is None:
        found = _kept(parsed, id=f"sent_{len(store.messages)}", folder_ids=[sent])
        store.messages.append(found)
        store.raws[found.id] = raw
    return MessageSummary.model_validate(found.model_dump())


def _kept(parsed: parse.ParsedMessage, **fields: Any) -> Message:
    """A stored message with all its source says, and ``fields``."""
    said = {**convert.summary_fields(parsed), **convert.message_fields(parsed)}
    return Message.model_validate({**said, **fields})


def list_drafts(store: Store, limit: int, cursor: str | None) -> Page[MessageSummary]:
    drafts = role_folder(store, FolderRole.DRAFTS)
    return messages.list_messages(store, drafts, limit, cursor, None)


def save_draft(store: Store, raw: bytes, replaces: str | None) -> MessageSummary:
    drafts = role_folder(store, FolderRole.DRAFTS)
    old = _draft(store, replaces) if replaces else None
    parsed = parse.ParsedMessage(raw)
    store.drafts_saved += 1
    draft = _kept(
        parsed,
        # Stable ids: a replaced draft keeps its id.
        id=old.id if old else f"draft_{store.drafts_saved}",
        folder_ids=[drafts],
        keywords=[Mark.DRAFT.value],
    )
    if old is not None:
        store.messages.remove(old)
    store.messages.append(draft)
    store.raws[draft.id] = raw
    return MessageSummary.model_validate(draft.model_dump())


def get_draft(store: Store, draft_id: str) -> bytes:
    return store.raws[_draft(store, draft_id).id]


def delete_draft(store: Store, draft_id: str) -> None:
    draft = _draft(store, draft_id)
    store.messages.remove(draft)
    store.raws.pop(draft.id, None)


def _draft(store: Store, draft_id: str) -> Message:
    drafts = role_folder(store, FolderRole.DRAFTS)
    for found in store.messages:
        if found.id == draft_id and drafts in found.folder_ids:
            return found
    raise missing("draft", draft_id)
