"""The page of a day: the counts of every instance, its actions by how
they ended, and the cards of an agent that declares which of its labels
want the owner, such as summarizing."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit import days, declared
from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.errors import MailboxUnavailableError
from benethos_mailbox_agents.records import Headline, MessageRef, StepResult
from benethos_mailbox_agents.runtime.review import Headlines
from benethos_mailbox_agents.store import Store
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import NOW, PROFILE, REF, SECRET, filled, newer, signed_in

TODAY = "/days/2026-11-27"
GIST = "<script>alert(1)</script> an offer"


def _summarizing(tmp_path: Path) -> None:
    filled(
        tmp_path / "summarizing" / "summarizing.db",
        PROFILE.model_copy(update={"agent": "summarizing"}),
        fields={"gist": GIST, "deadline": "Friday"},
    )


def test_the_day_shows_the_counts_and_the_actions(client: TestClient) -> None:
    signed_in(client)

    page = client.get(TODAY)

    assert page.status_code == 200
    assert '<td class="num">1</td>' in page.text
    assert "Set keyword, recorded 1" in page.text
    assert 'href="/days/2026-11-26"' in page.text
    assert "2026-11-28" not in page.text
    assert "Summaries of" not in page.text


def test_the_day_before_has_nothing_and_leads_forth(client: TestClient) -> None:
    signed_in(client)

    page = client.get("/days/2026-11-26").text

    assert 'href="/days/2026-11-25"' in page and 'href="/days/2026-11-27"' in page
    assert "Set keyword" not in page


def test_days_leads_to_today(client: TestClient) -> None:
    signed_in(client)

    assert client.get("/days").headers["location"] == TODAY


@pytest.mark.parametrize(
    "day",
    ["2026-11-28", "2026-13-01", "2026-1-1", "20261127", "<b>", "0001-01-01"],
)
def test_a_day_not_valid_or_to_come_is_refused(client: TestClient, day: str) -> None:
    signed_in(client)

    answer = client.get(f"/days/{day}")

    assert answer.status_code == 400
    assert day not in answer.text


def test_the_cards_of_summarizing_stand_on_its_day(
    client: TestClient, tmp_path: Path
) -> None:
    _summarizing(tmp_path)
    signed_in(client)

    page = client.get(TODAY).text

    assert "Summaries of summarizing" in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt; an offer" in page
    assert "<dd>Friday</dd>" in page
    assert "Billing\\u202e &lt;billing@example.org&gt;" in page
    assert 'href="/agents/summarizing/messages/acc1/m1"' in page
    assert "<script>alert" not in page


def test_a_message_decided_again_is_one_card_with_the_newer_fields(
    client: TestClient, tmp_path: Path
) -> None:
    _summarizing(tmp_path)
    with Store.open(tmp_path / "summarizing" / "summarizing.db") as store:
        store.add_step(
            REF,
            StepResult(
                step="decision",
                prompt_version="v2",
                model="m",
                result={
                    "label": "invoice",
                    "source": "model",
                    "fields": {"gist": "v2"},
                },
                at=NOW - timedelta(minutes=2),
            ),
            "alias",
        )
    signed_in(client)

    page = client.get(TODAY).text

    assert page.count('href="/agents/summarizing/messages/acc1/m1"') == 1
    assert "<dd>v2</dd>" in page and "an offer" not in page


def test_cards_follow_what_an_agent_declares_not_its_name(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _summarizing(tmp_path)
    monkeypatch.setattr(declared, "wants", lambda agent: None)
    signed_in(client)

    page = client.get(TODAY).text

    assert "Summaries of" not in page
    assert GIST.split()[-1] not in page


class _Away:
    async def headline(self, ref: MessageRef) -> Headline:
        raise MailboxUnavailableError("away")

    async def headlines(self, refs: list[MessageRef]) -> dict[MessageRef, Headline]:
        raise MailboxUnavailableError("away")


@asynccontextmanager
async def _away() -> AsyncIterator[Headlines]:
    yield _Away()


def test_cards_without_an_answer_show_their_ids(
    client: TestClient, cockpit: Cockpit, tmp_path: Path
) -> None:
    _summarizing(tmp_path)
    cockpit.mailbox = _away
    signed_in(client)

    page = client.get(TODAY).text

    assert "The mailbox service did not answer" in page
    assert ">m1<" in page and "billing@example.org" not in page


def test_cards_without_a_mailbox_say_why(tmp_path: Path) -> None:
    _summarizing(tmp_path)
    found = Cockpit(
        places=(sources.Files(tmp_path),),
        secret=SECRET,
        mailbox=None,
        now=lambda: NOW,
    )

    with TestClient(make_app(found), follow_redirects=False) as client:
        signed_in(client)
        page = client.get(TODAY).text

    assert "with a token of the mailbox service only" in page
    assert ">m1<" in page


def test_a_state_that_cannot_be_read_is_a_row_with_its_reason(
    client: TestClient, tmp_path: Path
) -> None:
    newer(tmp_path / "later" / "later.db")
    signed_in(client)

    page = client.get(TODAY)

    assert page.status_code == 200
    assert "unreadable" in page.text and "Set keyword, recorded 1" in page.text


def test_a_send_and_a_hand_over_show_how_they_ended(
    client: TestClient, tmp_path: Path
) -> None:
    with Store.open(tmp_path / "counting" / "counting.db") as store:
        for action, end in (("send_forward", "unknown"), ("hand_over", None)):
            row = store.add_action(
                REF,
                action=action,
                argument="x",
                before={},
                stage="full",
                executed=False,
                now=NOW,
            )
            store.mark_action_executed(row)
            if end:
                store.end_action(row, end)
    signed_in(client)

    page = client.get(TODAY).text

    assert "Send forward, unclear 1" in page and "Hand over, accepted 1" in page


@pytest.mark.parametrize(
    ("text", "found"),
    [("2026-12-03", date(2026, 12, 3)), ("2026-12-3", None), ("", None)],
)
def test_a_day_is_named_as_year_month_and_day(text: str, found: date | None) -> None:
    assert days.day_of(text) == found


def test_the_ways_of_a_day_are_words(client: TestClient) -> None:
    signed_in(client)

    past = client.get("/days/2026-11-26").text
    today = client.get("/days/2026-11-27").text

    assert '<a class="btn small" href="/days/2026-11-25">Earlier day</a>' in past
    assert '<a class="btn small" href="/days/2026-11-27">Later day</a>' in past
    assert '<a class="btn small" href="/days">Today</a>' in past
    assert '<a class="btn small" href="/days/2026-11-26">Earlier day</a>' in today
    assert "Later day" not in today and ">Today<" not in today
