"""What an agent may reach while it works, each as a narrow protocol.

The runtime hands an agent a :class:`Context`. Through it the agent asks
the model, finds earlier decisions alike, reads a thread and keeps its
open items, and nothing else: it
never holds the mailbox client, the gateway client or the state file, so
it cannot take an action past the runtime. See
docs/mailbox-agents/concept/agent-contract.md and docs/mailbox-agents/concept/safety.md.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, TypeVar

from pydantic import BaseModel

from ..records import MailMessage, MessageRef, OpenItem, Thread

__all__ = [
    "NO_ALIKE",
    "Alike",
    "AlikeTerms",
    "Context",
    "Items",
    "Model",
    "Neighbour",
    "Reader",
]

T = TypeVar("T", bound=BaseModel)


class Model(Protocol):
    """One model call with a schema, as the runtime offers it to an agent.

    The runtime counts the calls against the agent's limits, records model,
    tokens and duration, and keeps ``evidence``, the parts of the mail in
    ``content`` without the frame around them, for the evidence check. The
    answer is validated against ``schema`` before it is returned.
    """

    async def ask(
        self,
        *,
        system: str,
        content: str,
        schema: type[T],
        evidence: Sequence[str],
    ) -> T:
        """The answer of the model, validated against ``schema``."""


@dataclass(frozen=True, slots=True)
class Neighbour:
    """An earlier decision of the model alike a text: the message it was
    made for, the value it chose, and how alike, 1 the most."""

    message_id: str
    value: str
    similarity: float


@dataclass(frozen=True, slots=True)
class AlikeTerms:
    """On what terms earlier decisions settle a mail, from the settings:
    how alike one must be, 1 the most, how many must agree, and the share
    of mails in percent the model decides all the same."""

    threshold: float
    neighbours: int
    check_percent: int


class Alike(Protocol):
    """The earlier decisions of the model alike a text, as the runtime
    offers them to an agent. The runtime turns the text into a vector
    once per attempt, counts the call against the agent's limits and
    records it, and keeps the vector for the examples of the decision."""

    @property
    def terms(self) -> AlikeTerms:
        """The terms the settings name."""

    async def neighbours(
        self, space: str, text: str, *, least: float, thread_id: str | None
    ) -> list[Neighbour]:
        """The examples of ``space`` at least ``least`` alike ``text``,
        nearest first. Those of the thread ``thread_id`` and of the message
        itself are left out: a reply quotes the mail before it."""


class _NoAlike:
    """No earlier decision: for a context nothing is wired to, such as
    ``eval``, a peer over A2A, ``observe`` and the tick."""

    terms = AlikeTerms(threshold=1.0, neighbours=10, check_percent=100)

    async def neighbours(
        self, space: str, text: str, *, least: float, thread_id: str | None
    ) -> list[Neighbour]:
        return []


NO_ALIKE: Alike = _NoAlike()


class Reader(Protocol):
    """The mailbox, read-only."""

    async def message(self, ref: MessageRef) -> MailMessage:
        """The message as it is now."""

    async def thread(self, account_id: str, thread_id: str) -> Thread:
        """The conversation, its messages oldest first."""


class Items(Protocol):
    """The open items of an agent, with or without a deadline,
    docs/mailbox-agents/concept/state.md."""

    async def open(self, ref: MessageRef, thread_id: str | None, due: datetime) -> None:
        """Open an item for a message that has none, an item there already
        left as it is."""

    async def restart(self, ref: MessageRef, due: datetime) -> None:
        """Start an item again with a new deadline, unless a person closed it
        by taking the keyword off."""

    async def get(self, ref: MessageRef) -> OpenItem | None:
        """The item of a message, open or closed, or None."""

    async def in_thread(self, account_id: str, thread_id: str) -> list[OpenItem]:
        """The open items of a thread."""

    async def due(self, now: datetime) -> list[OpenItem]:
        """The open items whose deadline has come."""

    async def close(self, ref: MessageRef, reason: str) -> None:
        """Close the item of a message, saying why."""

    async def marked_closed(self, reasons: Sequence[str]) -> list[OpenItem]:
        """The closed items, closed for one of ``reasons``, whose keyword
        the agent set and has not seen taken off since."""


@dataclass(frozen=True, slots=True)
class Context:
    """What one step of an agent may reach. Its settings it has as
    ``self.settings``."""

    model: Model
    reader: Reader
    items: Items
    now: Callable[[], datetime]
    alike: Alike = NO_ALIKE
