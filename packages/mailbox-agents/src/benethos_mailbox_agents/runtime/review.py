"""What an agent decided and did, message by message, read from its
state file for a person to review: the command ``report`` prints it, the
cockpit shows it.

The state file holds ids only, so subject and sender are fetched from the
mailbox service at the moment of reading and are never stored: those of
a whole list in one go, those of one message on its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from pydantic import ValidationError

from ..errors import MailboxRefusedError
from ..records import Decision, Headline, MessageRef, StepResult
from ..store import ActionRow, MessageRow, Store

__all__ = ["Entry", "Headlines", "collect", "entry"]


class Headlines(Protocol):
    """The mailbox service, asked for what a review shows of a message."""

    async def headline(self, ref: MessageRef) -> Headline:
        """Its subject and its sender as they are now."""

    async def headlines(self, refs: list[MessageRef]) -> dict[MessageRef, Headline]:
        """The same of many, those the service finds."""


@dataclass
class Entry:
    """One message of the report."""

    row: MessageRow
    message: Headline | None
    decision: Decision | None
    model: str
    baseline: Decision | None
    actions: list[ActionRow] = field(default_factory=list)


def _latest(steps: list[StepResult], step: str) -> tuple[Decision | None, str]:
    """The decision of the last ``step`` of ``steps``, and its model. One
    that does not fit, such as a decision of a newer version, is none: the
    message shows without it."""
    found = [s for s in steps if s.step == step]
    if not found:
        return None, ""
    try:
        return Decision.model_validate(found[-1].result), found[-1].model
    except ValidationError:
        return None, found[-1].model


async def entry(store: Store, mailbox: Headlines | None, row: MessageRow) -> Entry:
    """The message of ``row`` with what the agent decided and did, its
    subject and sender fetched now unless ``mailbox`` is None."""
    message = None
    if mailbox is not None:
        try:
            message = await mailbox.headline(row.ref)
        except MailboxRefusedError:
            message = None
    return _entry(store, row, message)


def _entry(store: Store, row: MessageRow, message: Headline | None) -> Entry:
    steps = store.steps(row.ref)
    decision, model = _latest(steps, "decision")
    baseline, _ = _latest(steps, "baseline")
    return Entry(row, message, decision, model, baseline, store.actions(row.ref))


async def collect(
    store: Store,
    mailbox: Headlines | None,
    *,
    limit: int,
    state: str | None = None,
) -> list[Entry]:
    """The newest ``limit`` messages, in ``state`` if named, with their
    subjects and senders fetched now unless ``mailbox`` is None: one call
    per account. An account the service refuses shows its messages
    without them, the others keep theirs. A refused token ends the
    asking, since every further call would end the same way."""
    rows = store.messages(state, limit)
    found: dict[MessageRef, Headline] = {}
    if mailbox is not None:
        by_account: dict[str, list[MessageRef]] = {}
        for row in rows:
            by_account.setdefault(row.ref.account_id, []).append(row.ref)
        for refs in by_account.values():
            try:
                found.update(await mailbox.headlines(refs))
            except MailboxRefusedError as exc:
                if exc.token_refused:
                    break
    return [_entry(store, row, found.get(row.ref)) for row in rows]
