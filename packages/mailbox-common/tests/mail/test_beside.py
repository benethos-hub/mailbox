"""A long mail is read beside the event loop: nobody else waits. Each
test runs a loop of its own, since the package is tested without a plugin
for it."""

from __future__ import annotations

import asyncio
import threading

from benethos_mailbox_common.mail.beside import LONG, beside_the_loop


def _where() -> int:
    return threading.get_ident()


def test_a_short_text_is_read_at_once() -> None:
    found = asyncio.run(beside_the_loop(LONG, _where))
    assert found == threading.get_ident()


def test_a_long_text_is_read_in_a_thread() -> None:
    found = asyncio.run(beside_the_loop(LONG + 1, _where))
    assert found != threading.get_ident()


def test_the_loop_answers_while_a_long_text_is_read() -> None:
    begun, free = threading.Event(), threading.Event()

    def held(text: str) -> str:
        begun.set()
        assert free.wait(5)
        return text

    async def others() -> str:
        reading = asyncio.create_task(beside_the_loop(LONG + 1, held, "read"))
        while not begun.is_set():
            await asyncio.sleep(0.01)
        assert not reading.done()
        free.set()
        return await reading

    assert asyncio.run(others()) == "read"
