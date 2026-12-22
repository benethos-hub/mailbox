"""A long mail is read beside the event loop: nobody else waits."""

from __future__ import annotations

import asyncio
import threading

from benethos_mailbox_common.mail.beside import LONG, beside_the_loop


def _where() -> int:
    return threading.get_ident()


async def test_a_short_text_is_read_at_once() -> None:
    assert await beside_the_loop(LONG, _where) == threading.get_ident()


async def test_a_long_text_is_read_in_a_thread() -> None:
    assert await beside_the_loop(LONG + 1, _where) != threading.get_ident()


async def test_the_loop_answers_while_a_long_text_is_read() -> None:
    begun, free = threading.Event(), threading.Event()

    def held(text: str) -> str:
        begun.set()
        assert free.wait(5)
        return text

    reading = asyncio.create_task(beside_the_loop(LONG + 1, held, "read"))
    while not begun.is_set():
        await asyncio.sleep(0.01)
    assert not reading.done()
    free.set()
    assert await reading == "read"
