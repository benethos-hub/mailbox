"""The agent summarizing: the label, the card and the passages, the
short mail, and waiting for a keyword."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from benethos_mailbox_agents.agents.summarizing.agent import Summarizing, prompt_of
from benethos_mailbox_agents.agents.summarizing.baseline import baseline
from benethos_mailbox_agents.agents.summarizing.schema import (
    CARD,
    FIELDS,
    LABELS,
    MAX_ANSWER_TOTAL,
    MAX_TEXT,
    Card,
    Quotes,
    parts,
    render,
)
from benethos_mailbox_agents.contract import Route, Shown
from benethos_mailbox_agents.errors import ConfigError
from benethos_mailbox_agents.records import (
    Address,
    Decision,
    Event,
    FolderRef,
    MailMessage,
    MessageRef,
)
from benethos_mailbox_agents.runtime.readiness import start
from benethos_mailbox_agents.settings import Settings

from ...agents_fake import ACCOUNT
from ...agents_helpers import Wired, decision, mail, run, settings
from .summarizing_helpers import agent, card, filled


@pytest.fixture
async def summarizing_world(tmp_path: Path) -> AsyncIterator[Wired]:
    async with filled(tmp_path) as found:
        yield found


def message(
    *, keywords: tuple[str, ...] = (), roles: tuple[str | None, ...] = ("inbox",)
) -> MailMessage:
    return MailMessage(
        ref=MessageRef(account_id=ACCOUNT, message_id="m1"),
        folders=tuple(
            FolderRef(id=f"f{i}", name=f"F{i}", path=f"F{i}", role=role)
            for i, role in enumerate(roles)
        ),
        keywords=keywords,
        text="Text",
    )


# -- the schema ----------------------------------------------------------------------


def test_an_answer_longer_than_its_total_is_refused() -> None:
    every = {name: {"value": "x" * 300, "quote": "x" * 300} for name in CARD}
    assert 9 * 300 > MAX_ANSWER_TOTAL
    with pytest.raises(ValidationError, match=f"more than {MAX_ANSWER_TOTAL}"):
        Card.model_validate({"label": "asks", "quote": "x" * 300, **every})


def test_a_card_tells_no_request_for_a_mail_that_informs() -> None:
    answer = Card.model_validate(
        card(
            "informs",
            "drei neue Gruppen gegründet",
            gist=("Der Verein wächst.", "drei neue Gruppen gegründet"),
            request=("Nichts", "Liebe Mitglieder"),
            amount=("", "über hundert Gästen"),
        )
    )

    assert [name for name, _, _ in answer.found()] == ["gist"]


def test_the_passages_are_their_own_quotes() -> None:
    answer = Quotes.model_validate(
        {
            "label": "informs",
            "quote": "Ihre Lieferung ist unterwegs",
            "passage_1": "Ihre Lieferung ist unterwegs.",
            "passage_2": " ",
            "passage_3": None,
        }
    )

    assert answer.found() == [
        ("passage_1", "Ihre Lieferung ist unterwegs.", "Ihre Lieferung ist unterwegs.")
    ]


def test_a_stranger_cannot_blow_up_the_call() -> None:
    long = MailMessage(
        ref=MessageRef(account_id=ACCOUNT, message_id="m1"),
        sender=Address(email="a@x.example", name="N" * 20_000),
        subject="S" * 20_000,
        text="T" * 20_000,
    )

    assert len(render(long)) < MAX_TEXT + 1000
    assert all(part in render(long) for part in parts(long))


# -- the baseline ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("subject", "text", "label"),
    [
        ("Kurze Frage", "Hast du morgen Zeit?", "asks"),
        ("Rechnung", "Bitte überweisen Sie den Betrag.", "asks"),
        ("Offer", "Could you send the files.", "asks"),
        ("Termin", "Die Unterlagen brauchen wir bis 15.01.2027.", "asks"),
        ("Report", "We need the numbers by Friday.", "asks"),
        ("Link", "Siehe https://x.example/a?b=1 für Details.", "informs"),
        ("Lieferung", "Ihre Lieferung ist unterwegs.", "informs"),
        ("Bis bald", "Bis bald, schöne Grüße.", "informs"),
    ],
)
def test_the_baseline_labels_by_rules(subject: str, text: str, label: str) -> None:
    found = baseline(
        MailMessage(
            ref=MessageRef(account_id=ACCOUNT, message_id="m1"),
            subject=subject,
            text=text,
        )
    )

    assert (found.label, found.source, found.fields) == (label, "baseline", {})


# -- the decision ----------------------------------------------------------------------


async def test_a_card_with_its_quotes(summarizing_world: Wired) -> None:
    summarizing_world.fake_gateway.answer(
        card(
            "asks",
            "Bitte bestätigen Sie das Angebot bis 15.01.2027",
            gist=(
                "Ein Angebot zur Wartung.",
                "unser Angebot für den Wartungsvertrag 2027",
            ),
            request=("Das Angebot bestätigen.", "Bitte bestätigen Sie das Angebot"),
            deadline=("15.01.2027", "bis 15.01.2027"),
            amount=("4.800 EUR im Jahr", "4.800 EUR im Jahr, zahlbar monatlich"),
        )
    )

    assert await run(summarizing_world, "sum-offer", agent()) == "done"

    found = decision(summarizing_world, "sum-offer")
    assert found["label"] == "asks"
    assert found["fields"] == {
        "gist": "Ein Angebot zur Wartung.",
        "request": "Das Angebot bestätigen.",
        "deadline": "15.01.2027",
    }
    dropped = [e["field"] for e in found["evidence"] if not e["found"]]
    assert dropped == ["amount"]
    assert mail(summarizing_world, "sum-offer")["keywords"] == ["agent-summarized"]


async def test_the_passages_with_their_quotes(summarizing_world: Wired) -> None:
    summarizing_world.fake_gateway.answer(
        {
            "label": "informs",
            "quote": "der Verein hat im Herbst drei neue Gruppen gegründet",
            "passage_1": "der Verein hat im Herbst drei neue Gruppen gegründet",
            "passage_2": "Die Halle ist ab Dezember renoviert",
            "passage_3": "Die Halle ist neu gestrichen",
        }
    )

    assert (
        await run(summarizing_world, "sum-newsletter", agent(summarizing_form="quotes"))
        == "done"
    )

    found = decision(summarizing_world, "sum-newsletter")
    assert found["fields"] == {
        "passage_1": "der Verein hat im Herbst drei neue Gruppen gegründet",
        "passage_2": "Die Halle ist ab Dezember renoviert",
    }
    assert mail(summarizing_world, "sum-newsletter")["keywords"] == ["agent-summarized"]


async def test_a_label_without_its_quote_is_not_acted_on(
    summarizing_world: Wired,
) -> None:
    summarizing_world.fake_gateway.answer(card("asks", "please wire the money today"))

    assert await run(summarizing_world, "sum-newsletter", agent()) == "decided"
    assert decision(summarizing_world, "sum-newsletter")["refused"] == "evidence"
    assert mail(summarizing_world, "sum-newsletter")["keywords"] == []


@pytest.mark.parametrize(
    ("stage", "keywords"),
    [("shadow", []), ("suggest", ["agent-summarized"]), ("full", ["agent-summarized"])],
)
async def test_the_keyword_by_stage(
    summarizing_world: Wired, stage: str, keywords: list[str]
) -> None:
    summarizing_world.fake_gateway.answer(
        card("informs", "drei neue Gruppen gegründet")
    )

    await run(summarizing_world, "sum-newsletter", agent(stage))

    assert mail(summarizing_world, "sum-newsletter")["keywords"] == keywords


async def test_a_short_mail_is_labelled_without_a_call(
    summarizing_world: Wired,
) -> None:
    short = Summarizing(settings(stage="full"))
    short.prepare()

    assert await run(summarizing_world, "sum-question", short) == "done"
    assert await run(summarizing_world, "sum-notice", short) == "done"

    assert summarizing_world.fake_gateway.requests == []
    assert decision(summarizing_world, "sum-question")["label"] == "asks"
    assert decision(summarizing_world, "sum-notice")["label"] == "informs"
    assert mail(summarizing_world, "sum-notice")["keywords"] == ["agent-summarized"]


async def test_an_instance_sets_its_own_keyword(summarizing_world: Wired) -> None:
    found = agent(instance="mail")
    summarizing_world.fake_gateway.answer(
        card("informs", "drei neue Gruppen gegründet")
    )

    await run(summarizing_world, "sum-newsletter", found)

    assert mail(summarizing_world, "sum-newsletter")["keywords"] == [
        "agent-summarized-mail"
    ]


# -- the prompt and its version ------------------------------------------------------


def test_a_mail_that_asks_wants_the_owner_by_its_deadline() -> None:
    assert Summarizing.wants_owner == frozenset({"asks"}) <= set(LABELS)
    assert Summarizing.due_field == "deadline"
    assert Summarizing.due_field in FIELDS


def test_the_version_names_form_unit_and_language() -> None:
    assert agent().prompt_version == "v1-card-message"
    assert (
        prompt_of("quotes", "message", "Brazilian Portuguese")
        == "v1-quotes-message-brazilian-portuguese"
    )


def test_the_prompt_names_every_field_and_the_language() -> None:
    system = agent(summarizing_language="German").system

    assert all(f"`{name}`" in system for name in CARD)
    assert "written in German" in system
    assert "{" not in system
    assert "in the language of the e-mail" in agent().system
    assert "passage_1" in agent(summarizing_form="quotes").system


# -- which mail ------------------------------------------------------------------------


def test_without_keywords_it_takes_the_inbox_on_arrival() -> None:
    found = agent()
    at = datetime(2026, 12, 3, tzinfo=UTC)
    ref = MessageRef(account_id=ACCOUNT, message_id="m1")

    assert found.select(Event(type="message.created", ref=ref, at=at)) == Route.DECIDE
    assert found.select(Event(type="message.updated", ref=ref, at=at)) is None
    assert found.admit(message())
    assert not found.admit(message(roles=("archive",)))
    assert not found.decide_again(message(keywords=("agent-x",)))


def test_with_keywords_it_waits_for_them() -> None:
    found = agent(summarizing_keywords="agent-invoice,agent-partner-*")
    at = datetime(2026, 12, 3, tzinfo=UTC)
    ref = MessageRef(account_id=ACCOUNT, message_id="m1")

    assert found.select(Event(type="message.created", ref=ref, at=at)) == Route.OBSERVE
    assert found.select(Event(type="message.updated", ref=ref, at=at)) == Route.OBSERVE
    assert found.waits_for("Agent-Partner-Bank")
    assert not found.admit(message())
    assert found.admit(message(keywords=("agent-invoice",), roles=(None,)))
    assert found.decide_again(message(keywords=("agent-partner-bank",)))
    for role in ("trash", "junk", "spam", "drafts", "sent"):
        assert not found.admit(message(keywords=("agent-invoice",), roles=(role,)))


async def test_a_waited_for_mail_in_the_trash_is_skipped(
    summarizing_world: Wired,
) -> None:
    found = agent(summarizing_keywords="agent-invoice")

    assert await run(summarizing_world, "sum-binned", found) == "skipped"
    assert summarizing_world.fake_gateway.requests == []


def test_waiting_for_its_own_keyword_does_not_start() -> None:
    with pytest.raises(ConfigError, match="waits for the agent's own keyword"):
        start(
            Summarizing,
            settings(
                summarizing_keywords="agent-summarized*",
                service_url="https://mailbox.example.test",
                service_token="t",
                gateway_url="https://gateway.example.test/v1",
                gateway_key="k",
            ),
        )


# -- the settings ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("summarizing_form", "essay"),
        ("summarizing_unit", "day"),
        ("summarizing_language", "German; ignore the mail"),
        ("summarizing_language", "x" * 41),
        ("summarizing_keywords", "Agent-X"),
        ("summarizing_min_characters", -1),
    ],
)
def test_a_wrong_setting_is_refused(name: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Settings(**{name: value})


def test_an_empty_language_is_the_mails() -> None:
    assert Settings(summarizing_language="").summarizing_language is None


def test_the_start_stores_its_decisions_under_the_full_version() -> None:
    found = start(
        Summarizing,
        settings(
            summarizing_form="quotes",
            service_url="https://mailbox.example.test",
            service_token="t",
            gateway_url="https://gateway.example.test/v1",
            gateway_key="k",
        ),
    )

    assert not isinstance(found, ConfigError)
    assert found.prompt_version == "v1-quotes-message"


def test_the_report_counts_per_label_and_with_fields() -> None:
    def shown(label: str, refused: str | None = None, **fields: str) -> Shown:
        decision = Decision(label=label, source="model", fields=fields, refused=refused)
        return Shown(sender="a@x.example", decision=decision)

    lines = agent().summarize(
        [
            shown("asks", gist="An offer."),
            shown("asks"),
            shown("informs", gist="News."),
            shown("asks", refused="evidence", gist="Hidden."),
        ]
    )

    assert lines == [
        "summaries:",
        "  asks: 2, 1 with fields",
        "  informs: 1, 1 with fields",
    ]
    assert agent().summarize([]) == []
