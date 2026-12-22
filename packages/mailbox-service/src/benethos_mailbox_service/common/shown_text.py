"""The text of a mail's HTML for code on the event loop. A stranger
writes that HTML, and reading a long one takes seconds, in which no
other request would be answered."""

from __future__ import annotations

import anyio

from benethos_mailbox_common.mail import plaintext

# Characters read at once, in well under a tenth of a second.
LONG = 50_000


async def shown_text(text: str | None, html: str | None) -> str:
    """``plaintext.mail_text``, a long HTML read in a worker thread."""
    if html is None or len(html) <= LONG:
        return plaintext.mail_text(text, html)
    return await anyio.to_thread.run_sync(plaintext.mail_text, text, html)
