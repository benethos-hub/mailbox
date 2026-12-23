"""Messages in their own format (RFC 5322), whichever protocol carries them.

``compose`` builds an outgoing message, ``outbound`` makes a stored one
ready to go out, ``parse`` reads one, ``convert`` turns a parsed message
into the neutral model. IMAP, POP3 and any adapter that sees raw messages
share them. The domain uses ``compose`` for replies.
``fields`` reads and writes one header field, and ``ThreadHeaders``
holds those that tie a message to its conversation. ``authentication``
reads the receiving server's check of the sender. The text of an HTML-only
mail comes from ``benethos_mailbox_common.mail.plaintext``. ``apart``
reads a long mail in a thread. Callers
import the modules from here, ``from ..mail import compose``, and call
``compose.message(...)``.
"""

from __future__ import annotations

from . import authentication, compose, convert, fields, outbound, parse
from .apart import apart
from .fields import ThreadHeaders

__all__ = [
    "ThreadHeaders",
    "apart",
    "authentication",
    "compose",
    "convert",
    "fields",
    "outbound",
    "parse",
]
