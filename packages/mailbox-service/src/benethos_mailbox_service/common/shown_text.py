"""Texts of a stranger's length: the text of a mail's HTML for code on
the event loop, where reading a long one takes seconds in which no other
request would be answered, and a text cut for a record that is kept."""

from __future__ import annotations

import anyio

from benethos_mailbox_common.mail import plaintext

# Characters read at once, in well under a tenth of a second.
LONG = 50_000


def cut(text: str, most: int) -> str:
    """``text`` with at most ``most`` characters of it: its start and its
    end, and between them how many are left out."""
    if len(text) <= most:
        return text
    end = most // 2
    left_out = len(text) - most
    return f"{text[: most - end]} … {left_out} characters … {text[-end:]}"


async def shown_text(text: str | None, html: str | None) -> str:
    """``plaintext.mail_text``, a long HTML read in a worker thread."""
    if html is None or len(html) <= LONG:
        return plaintext.mail_text(text, html)
    return await anyio.to_thread.run_sync(plaintext.mail_text, text, html)
