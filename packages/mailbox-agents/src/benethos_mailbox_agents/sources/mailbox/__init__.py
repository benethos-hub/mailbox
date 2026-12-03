"""The mailbox service: the only package that imports benethos_mailbox_client.

It offers what the agents need of the service and nothing else: its
version and whether it matches this package's (by :mod:`..versions`),
the change feed, the messages of the last days for a backfill, the
accounts, a message, the subjects of many, a thread, the folders,
a keyword set or taken off, a move, a folder made, a forward put into
the drafts folder, that draft handed to the outbox and its job read, and
what the user may do to send. A message is sent only as a draft the
outbox sends: there is no way here to send a message at once, to delete
or to trash, so the runtime cannot do any of it whatever an agent asks.
Which folder may be made, to whom a forward goes and which draft is sent
is the runtime's to decide. Every answer
is turned into a record of :mod:`records`, and every failure into an error
of :mod:`errors`. See docs/mailbox-agents/concept/mailbox-service.md.

``service`` holds :class:`Mailbox`, ``calls`` turns the client's errors
into the agents' own, ``mappers`` its answers into records, and
``connecting`` opens a client. The other layers import this package alone.
"""

from __future__ import annotations

from .connecting import connect
from .service import Mailbox

__all__ = ["Mailbox", "connect"]
