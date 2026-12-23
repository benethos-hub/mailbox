"""The unit thread of summarizing: the earlier mails of a thread given
beside the mail to summarize, within the budget of the text."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from benethos_mailbox_agents.agents.summarizing.agent import Summarizing
from benethos_mailbox_agents.agents.summarizing.schema import CARD, MAX_TEXT
from benethos_mailbox_agents.agents.summarizing.thread import MAX_MESSAGES

from ...agents_fake import wire_message
from ...agents_helpers import Wired, decision, run, settings, wired


def card(label: str, quote: str, **fields: tuple[str, str]) -> dict[str, Any]:
    found: dict[str, Any] = {"label": label, "quote": quote}
    for name in CARD:
        given = fields.get(name)
        found[name] = None if given is None else {"value": given[0], "quote": given[1]}
    return found


def agent(unit: str = "thread") -> Summarizing:
    found = Summarizing(
        settings(stage="full", summarizing_unit=unit, summarizing_min_characters=0)
    )
    found.prepare()
    return found


def mail(message_id: str, day: int, text: str, thread: str | None = "t1") -> Any:
    return wire_message(
        message_id,
        subject="Wartung 2027",
        sender="vertrieb@supplier.example",
        text=text,
        thread_id=thread,
        date=f"2026-11-{day:02d}T08:00:00+00:00",
    )


@pytest.fixture
async def thread_world(tmp_path: Path) -> AsyncIterator[Wired]:
    async with wired(tmp_path) as found:
        for message in (
            mail("old", 1, "Wir bieten Ihnen die Wartung für 4.800 EUR im Jahr an."),
            mail("mid", 2, "Haben Sie unser Angebot schon gelesen?"),
            mail("new", 3, "Bitte geben Sie uns bis Freitag Bescheid."),
            mail("alone", 4, "Eine Mail ohne Thread, bitte lesen.", thread=None),
        ):
            found.service.add(message, change=None)
        yield found


def given(world: Wired) -> str:
    """The content of the one call the model was asked."""
    body = world.fake_gateway.bodies()[-1]
    return str(body["messages"][-1]["content"])


async def test_the_earlier_mails_come_first_oldest_first(thread_world: Wired) -> None:
    thread_world.fake_gateway.answer(
        card(
            "asks",
            "Bitte geben Sie uns bis Freitag Bescheid",
            amount=("4.800 EUR im Jahr", "Wartung für 4.800 EUR im Jahr"),
            deadline=("Freitag", "bis Freitag Bescheid"),
        )
    )

    assert await run(thread_world, "new", agent()) == "done"

    content = given(thread_world)
    assert content.index("Earlier e-mail 1 of 2") < content.index("4.800 EUR")
    assert content.index("4.800 EUR") < content.index("Haben Sie unser Angebot")
    assert content.index("Haben Sie") < content.index("The e-mail to summarize")
    assert content.index("The e-mail to summarize") < content.index("bis Freitag")
    found = decision(thread_world, "new")
    assert found["fields"] == {"amount": "4.800 EUR im Jahr", "deadline": "Freitag"}
    assert len(thread_world.fake_gateway.requests) == 1


async def test_a_mail_without_a_thread_and_the_unit_message_are_alone(
    thread_world: Wired,
) -> None:
    thread_world.fake_gateway.answer(
        card("asks", "Eine Mail ohne Thread, bitte lesen"),
        card("asks", "Bitte geben Sie uns bis Freitag Bescheid"),
    )

    await run(thread_world, "alone", agent())
    alone = given(thread_world)
    await run(thread_world, "new", agent("message"))
    by_message = given(thread_world)

    for content in (alone, by_message):
        assert "Earlier e-mail" not in content
        assert content.startswith("From: vertrieb@supplier.example")


async def test_the_first_mail_of_a_thread_is_alone(thread_world: Wired) -> None:
    thread_world.fake_gateway.answer(card("informs", "die Wartung für 4.800 EUR"))

    await run(thread_world, "old", agent())

    assert "Earlier e-mail" not in given(thread_world)


async def test_the_earlier_mails_fill_only_what_is_left_of_the_budget(
    tmp_path: Path,
) -> None:
    async with wired(tmp_path) as world:
        for message in (
            mail("old", 1, "A" * 50),
            mail("mid", 2, "B" * 50),
            mail("new", 3, "C" * (MAX_TEXT - 30)),
        ):
            world.service.add(message, change=None)
        world.fake_gateway.answer(card("informs", "C" * 40))

        await run(world, "new", agent())

        content = given(world)
        assert "Earlier e-mail 1 of 1" in content
        assert "B" * 30 in content and "B" * 31 not in content
        assert "A" not in content.replace("Subject", "")


async def test_at_most_ten_mails_are_given(tmp_path: Path) -> None:
    async with wired(tmp_path) as world:
        for day in range(1, 16):
            world.service.add(
                mail(f"m{day}", day, f"Nachricht Nummer {day}."), change=None
            )
        world.fake_gateway.answer(card("informs", "Nachricht Nummer 15."))

        await run(world, "m15", agent())

        content = given(world)
        earlier = MAX_MESSAGES - 1
        assert f"Earlier e-mail 1 of {earlier}" in content
        assert "Nachricht Nummer 6." in content
        assert "Nachricht Nummer 5." not in content


async def test_the_date_decides_among_mails_received_at_once(tmp_path: Path) -> None:
    """Mail put in at once, as a copy or an import, shares its received
    time, and the service leaves those in the order they came."""
    async with wired(tmp_path) as world:
        for message in (
            mail("new", 3, "Bitte geben Sie uns bis Freitag Bescheid."),
            mail("old", 1, "Wir bieten Ihnen die Wartung für 4.800 EUR im Jahr an."),
        ):
            message["received"] = "2026-12-01T09:00:00+00:00"
            world.service.add(message, change=None)
        world.fake_gateway.answer(card("asks", "Bitte geben Sie uns bis Freitag"))

        await run(world, "new", agent())

        content = given(world)
        assert "Earlier e-mail 1 of 1" in content
        assert content.index("4.800 EUR") < content.index("The e-mail to summarize")


@pytest.mark.parametrize(("day", "before"), [(1, 0), (9, 2)])
async def test_a_mail_the_list_leaves_out_has_only_those_before_it(
    tmp_path: Path, day: int, before: int
) -> None:
    """The service lists the newest mails of a long thread. A mail older
    than those has none before it there, one too new for the list has
    all."""
    async with wired(tmp_path) as world:
        world.service.add(mail("m", day, "Bitte lesen, danke."), change=None)
        for n in (5, 6):
            world.service.add(mail(f"m{n}", n, f"Nachricht {n}."), change=None)

        def without(request: httpx.Request) -> httpx.Response | None:
            if "/threads/" not in request.url.path:
                return None
            world.service.instead = None
            found = world.service.handle(request).json()
            found["messages"] = [m for m in found["messages"] if m["id"] != "m"]
            return httpx.Response(200, json=found)

        world.service.instead = without
        world.fake_gateway.answer(card("informs", "Bitte lesen"))

        await run(world, "m", agent())

        assert given(world).count("Nachricht ") == before


def test_the_prompt_and_its_version_name_the_thread() -> None:
    thread, alone = agent(), agent("message")

    assert thread.prompt_version == "v1-card-thread"
    assert "earlier\ne-mails of its thread" in thread.system
    assert "earlier" not in alone.system
