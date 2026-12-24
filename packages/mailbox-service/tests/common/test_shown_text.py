"""A long HTML mail is read beside the event loop: nobody else waits."""

from __future__ import annotations

import re
import threading
from pathlib import Path

import anyio
import pytest

from benethos_mailbox_common.mail.beside import LONG
from benethos_mailbox_service.common import shown_text as module
from benethos_mailbox_service.common.shown_text import shown_text


async def test_the_text_is_that_of_the_shared_reader() -> None:
    assert await shown_text("Hi", "<p>Other</p>") == "Hi"
    assert await shown_text(" ", "<p>Hello</p>") == "Hello"
    assert await shown_text(None, None) == ""
    long = "<p>Hello</p>" * LONG
    assert (await shown_text(None, long)).startswith("Hello")


async def test_a_long_mail_leaves_the_loop_to_others(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reading, done = threading.Event(), threading.Event()

    def slow(text: str | None, html: str | None) -> str:
        reading.set()
        assert done.wait(5)
        return "read"

    monkeypatch.setattr(module.plaintext, "mail_text", slow)
    found: list[str] = []

    async def read() -> None:
        found.append(await shown_text(None, "<b>x" * LONG))

    async with anyio.create_task_group() as group:
        group.start_soon(read)
        with anyio.fail_after(4):
            while not reading.is_set():
                await anyio.sleep(0.01)
        # The loop answers while the mail is read.
        assert found == []
        done.set()
    assert found == ["read"]


def test_no_front_end_and_no_answer_reads_html_on_the_loop() -> None:
    """The one caller beside it writes the text part of a message, whose
    HTML ``Composer.make`` has read before."""
    source = Path(module.__file__).parents[1]
    callers = {
        path.relative_to(source).as_posix()
        for path in source.rglob("*.py")
        # Its error alone may be caught anywhere.
        if re.search(r"plaintext\.(?!UnreadableError)", path.read_text("utf-8"))
    }
    assert callers == {"common/shown_text.py", "data/mail/compose.py"}
