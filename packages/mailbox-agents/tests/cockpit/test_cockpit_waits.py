"""What does not answer, on the pages: the loop that waits for an account
or an upstream, and an account whose mail cannot be named."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.errors import AccountUnavailableError
from benethos_mailbox_agents.records import Headline, MessageRef
from benethos_mailbox_agents.runtime.review import Headlines
from benethos_mailbox_agents.store import Store
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import NOW, PROFILE, REF, SECRET, filled, signed_in

OTHER = MessageRef(account_id="acc2", message_id="m9")


class _OneAccount:
    """The service with one account that answers."""

    async def headline(self, ref: MessageRef) -> Headline:
        return Headline(ref=ref, subject=f"About {ref.message_id}")

    async def headlines(self, refs: list[MessageRef]) -> dict[MessageRef, Headline]:
        if any(ref.account_id != REF.account_id for ref in refs):
            raise AccountUnavailableError("away", refs[0].account_id)
        return {ref: await self.headline(ref) for ref in refs}


@asynccontextmanager
async def _one_account() -> AsyncIterator[Headlines]:
    yield _OneAccount()


def _client(folder: Path) -> TestClient:
    cockpit = Cockpit(
        places=(sources.Files(folder),),
        secret=SECRET,
        mailbox=_one_account,
        now=lambda: NOW,
    )
    client = TestClient(make_app(cockpit), follow_redirects=False)
    signed_in(client)
    return client


@pytest.mark.parametrize(
    ("code", "said"),
    [
        (
            "account_unavailable: acc2",
            "waits for account acc2 since 2026-11-27 09:00 UTC, the others go on",
        ),
        (
            "budget_spent",
            "waits for the gateway since 2026-11-27 09:00 UTC: "
            "the budget of its key is spent",
        ),
        (
            "mailbox_unavailable",
            "waits for the mailbox service since 2026-11-27 09:00 UTC "
            "(mailbox_unavailable)",
        ),
    ],
)
def test_a_running_agent_that_waits_needs_the_owner(
    tmp_path: Path, code: str, said: str
) -> None:
    filled(tmp_path / "counting.db")
    # Held open: a running loop.
    with Store.open(tmp_path / "counting.db") as store:
        store.set_waiting(code, NOW - timedelta(hours=3))
        store.set_progress(NOW)
        client = _client(tmp_path)
        overview = client.get("/").text
        agents, instance = client.get("/agents").text, client.get("/agents/counting")

    for page in (overview, agents, instance.text):
        assert said in page, page
    assert "What does not answer" in overview
    assert "Nothing needs you" not in overview
    assert '<span class="tag warn">1</span>' in overview
    assert "healthy" in agents


def test_a_stopped_agent_waits_for_nothing(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db")
    with Store.open(tmp_path / "counting.db") as store:
        store.set_waiting("gateway_unavailable", NOW - timedelta(hours=3))
    client = _client(tmp_path)

    assert "waits for" not in client.get("/").text
    assert "waits for" not in client.get("/agents").text


def test_one_account_away_leaves_the_others_their_names(tmp_path: Path) -> None:
    path = filled(tmp_path / "summarizing.db", PROFILE)
    with Store.open(path) as store:
        store.enqueue(OTHER, NOW - timedelta(minutes=3))
        store.set_state(OTHER, "done", NOW - timedelta(minutes=3))
    page = _client(tmp_path).get("/agents/summarizing").text

    assert "About m1" in page and "About m9" not in page
    assert "An account did not answer: its mail shows the ids alone." in page
    assert "The mailbox service did not answer" not in page


def test_a_code_with_a_mark_of_direction_shows_it_escaped(tmp_path: Path) -> None:
    """What the state notes of a wait is a value of the state like any
    other: no mark in it turns the line on a page around."""
    filled(tmp_path / "counting.db")
    with Store.open(tmp_path / "counting.db") as store:
        store.set_waiting("co\u202ede\x1b", NOW - timedelta(hours=3))
        store.set_progress(NOW)
        client = _client(tmp_path)
        pages = [client.get(at).text for at in ("/", "/agents", "/agents/counting")]

    for page in pages:
        assert "co\\u202ede\\x1b" in page
        assert "\u202e" not in page and "\x1b" not in page
