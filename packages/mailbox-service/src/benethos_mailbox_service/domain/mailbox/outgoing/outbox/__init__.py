"""The outbox: a send put into the drafts folder now and handed to the
provider later. ``Outbox`` puts it in, ``OutboxJobs`` shows and cancels
what waits, ``QueuedSend`` sends one job, ``OutboxRunner`` what is due.
``DraftsInHand`` is shared with the direct send of a draft.
"""

from __future__ import annotations

from .jobs import OutboxJobs
from .queued import QueuedSend
from .queueing import RETRY_HOURS, DraftsInHand, Outbox
from .runner import OutboxRunner

__all__ = [
    "RETRY_HOURS",
    "DraftsInHand",
    "Outbox",
    "OutboxJobs",
    "OutboxRunner",
    "QueuedSend",
]
