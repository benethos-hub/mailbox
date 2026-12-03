"""The form text of summarizing, and its evaluation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from benethos_mailbox_agents.agents.summarizing.agent import Summarizing
from benethos_mailbox_agents.agents.summarizing.schema import Card, Text
from benethos_mailbox_agents.evaluation.gold import GoldItem
from benethos_mailbox_agents.evaluation.report import build
from benethos_mailbox_agents.evaluation.report import render as rendered
from benethos_mailbox_agents.evaluation.run import evaluate

from ...agents_fake import ACCOUNT
from ...agents_helpers import Wired, decision, mail, run
from .summarizing_helpers import agent, card, filled


@pytest.fixture
async def text_world(tmp_path: Path) -> AsyncIterator[Wired]:
    async with filled(tmp_path) as found:
        yield found


# -- the evaluation ------------------------------------------------------------------


async def test_the_report_counts_the_quotes_kept_and_dropped(
    text_world: Wired,
) -> None:
    items = [
        GoldItem(
            account_id=ACCOUNT,
            message_id="sum-offer",
            label="asks",
            fields={"deadline": "15.01.2027", "amount": "4.800 EUR im Jahr"},
        ),
        GoldItem(account_id=ACCOUNT, message_id="sum-newsletter", label="informs"),
    ]
    text_world.fake_gateway.answer(
        card(
            "asks",
            "Bitte bestätigen Sie das Angebot bis 15.01.2027",
            gist=("Ein Angebot.", "unser Angebot für den Wartungsvertrag 2027"),
            deadline=("15.01.2027", "bis 15.01.2027"),
            amount=("4.800 EUR im Jahr", "4.800 EUR im Jahr, zahlbar monatlich"),
        ),
        card(
            "informs",
            "drei neue Gruppen gegründet",
            gist=("Der Verein wächst.", "der Verein wächst und wächst"),
        ),
    )
    the_agent = agent()

    outcomes = await evaluate(
        the_agent,
        items,
        reader=text_world.mailbox,
        gateway=text_world.gateway,
        store=text_world.store,
        now=text_world.clock,
    )
    report = build(the_agent, "alias", outcomes, text_world.clock())

    model = report["model"]
    assert model["agreed"] == 2
    assert model["fields"]["deadline"]["right"] == 1
    assert model["fields"]["amount"]["missing"] == 1
    assert model["evidence"] == {
        "amount": {"kept": 0, "dropped": 1},
        "deadline": {"kept": 1, "dropped": 0},
        "gist": {"kept": 1, "dropped": 1},
    }
    assert "  quote of gist: kept 1, dropped 1" in rendered(report)


# -- the form text -------------------------------------------------------------------


def paragraph(value: str, quote: str, *passages: str | None) -> dict[str, Any]:
    """An answer of the form text."""
    found: dict[str, Any] = {
        "label": "informs",
        "quote": "drei neue Gruppen gegründet",
        "text": {"value": value, "quote": quote},
        "passage_2": None,
        "passage_3": None,
    }
    for name, given in zip(("passage_2", "passage_3"), passages, strict=False):
        found[name] = given
    return found


async def test_a_paragraph_with_its_passages(text_world: Wired) -> None:
    text_world.fake_gateway.answer(
        paragraph(
            "Der Verein ist gewachsen und hat die Halle renoviert.",
            "der Verein hat im Herbst drei neue Gruppen gegründet",
            "Die Halle ist ab Dezember renoviert",
            "Die Halle ist neu gestrichen",
        )
    )

    assert (
        await run(text_world, "sum-newsletter", agent(summarizing_form="text"))
        == "done"
    )

    found = decision(text_world, "sum-newsletter")
    assert found["fields"] == {
        "text": "Der Verein ist gewachsen und hat die Halle renoviert.",
        "passage_2": "Die Halle ist ab Dezember renoviert",
    }


async def test_a_paragraph_whose_main_passage_is_not_found_is_dropped(
    text_world: Wired,
) -> None:
    text_world.fake_gateway.answer(
        paragraph(
            "Der Verein löst sich auf.",
            "der Verein löst sich zum Jahresende auf",
            "Die Halle ist ab Dezember renoviert",
        )
    )

    await run(text_world, "sum-newsletter", agent(summarizing_form="text"))

    found = decision(text_world, "sum-newsletter")
    assert found["fields"] == {"passage_2": "Die Halle ist ab Dezember renoviert"}
    assert [e["field"] for e in found["evidence"] if not e["found"]] == ["text"]


async def test_a_paragraph_longer_than_600_characters_is_refused(
    text_world: Wired,
) -> None:
    text_world.fake_gateway.answer(
        paragraph("x" * 601, "der Verein hat im Herbst drei neue Gruppen gegründet")
    )

    state = await run(text_world, "sum-newsletter", agent(summarizing_form="text"))

    assert state != "done"
    assert mail(text_world, "sum-newsletter")["keywords"] == []


def test_the_paragraph_may_hold_600_characters_every_other_value_300() -> None:
    Text.model_validate(paragraph("x" * 600, "quote"))
    with pytest.raises(ValidationError, match="more than 300"):
        Text.model_validate(paragraph("short", "q" * 301))
    with pytest.raises(ValidationError, match="more than 300"):
        Card.model_validate(card("asks", "quote", gist=("x" * 301, "quote")))
    assert Summarizing.limits.answer_text == 600
