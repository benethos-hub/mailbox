"""One turn at a time, shared out by caller."""

from __future__ import annotations

from collections.abc import Callable

import anyio
import httpx
import pytest

from benethos_mailbox_mcp.tools import handover
from benethos_mailbox_mcp.tools.turns import Turns

from ..attachment_helpers import call, files, serving


async def _order(turns: Turns, asked: list[str]) -> list[str]:
    """Who was served in which order, all having asked, in the order of
    ``asked``, while the first of them held the turn."""
    served: list[str] = []
    began = anyio.Event()

    async def one(who: str) -> None:
        await turns.take(who[0])
        served.append(who)
        await began.wait()
        turns.give_back()

    async with anyio.create_task_group() as tasks:
        for who in asked:
            tasks.start_soon(one, who)
            await anyio.wait_all_tasks_blocked()
        began.set()
    return served


@pytest.mark.parametrize(
    ("asked", "served"),
    [
        # One caller alone: in the order asked.
        (["a1", "a2", "a3"], ["a1", "a2", "a3"]),
        # A caller's further ones go behind the first of every other.
        (["a1", "a2", "a3", "b1"], ["a1", "b1", "a2", "a3"]),
        (["a1", "a2", "b1", "c1"], ["a1", "b1", "c1", "a2"]),
        # And no caller's first ones keep the second of another waiting
        # for good: the turns go round.
        (["a1", "a2", "b1", "b2", "b3"], ["a1", "b1", "a2", "b2", "b3"]),
    ],
)
async def test_the_turns_go_round_by_caller(
    asked: list[str], served: list[str]
) -> None:
    assert await _order(Turns(), asked) == served


async def test_a_wait_given_up_leaves_the_turn_to_the_next() -> None:
    turns = Turns()
    await turns.take("a")
    with pytest.raises(TimeoutError), anyio.fail_after(0.01):
        await turns.take("b")
    turns.give_back()
    with anyio.fail_after(1):
        await turns.take("c")


async def test_a_turn_given_as_the_wait_is_given_up_goes_on() -> None:
    """The next one has it, though the one it was given to is gone."""
    turns = Turns()
    await turns.take("a")
    async with anyio.create_task_group() as tasks:
        gone = anyio.CancelScope()

        async def late() -> None:
            with gone:
                await turns.take("b")

        tasks.start_soon(late)
        await anyio.wait_all_tasks_blocked()
        gone.cancel()
        turns.give_back()
    with anyio.fail_after(1):
        await turns.take("c")


async def test_a_second_file_of_one_caller_waits_behind_the_others(
    make_client: Callable,
) -> None:
    """One caller's file is on its way and its second waits. Another
    caller asks after that and has its file first."""
    held, free = anyio.Event(), anyio.Event()
    plain = serving(b"data", "application/zip", "a.zip")

    async def slow(request: httpx.Request) -> httpx.Response:
        held.set()
        await free.wait()
        return plain(request)

    make_client(slow)
    served: list[str] = []

    async def one(who: str, name: str) -> None:
        with handover.handing_over(None, who):
            assert files(await call(as_file=True))
        served.append(name)

    async with anyio.create_task_group() as tasks:
        for who, name in (("alice", "a1"), ("alice", "a2"), ("bob", "b1")):
            tasks.start_soon(one, who, name)
            await anyio.wait_all_tasks_blocked()
        assert held.is_set()
        free.set()
    assert served == ["a1", "b1", "a2"]
