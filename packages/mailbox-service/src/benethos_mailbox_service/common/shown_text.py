"""Texts of a stranger's length: the text of a mail's HTML for code on
the event loop, where reading a long one takes seconds in which no other
request would be answered, and a text cut for a record that is kept."""

from __future__ import annotations

from benethos_mailbox_common.mail import beside, plaintext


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
    length = len(html or "")
    return await beside.beside_the_loop(length, plaintext.mail_text, text, html)
