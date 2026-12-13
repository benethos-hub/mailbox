"""The tag of a forward takes its colour from how the send ended: sent
is a success, failed and cancelled are not, a send that waits or ended
unclear or gone is a warning. Every other action carried out stays a
success, one not carried out has no colour."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_agents.store import Store

from .cockpit_helpers import NOW, REF, signed_in

TARGET = "inline:books@example.org"


def _tag_of(page: str, argument: str) -> str:
    [found] = re.findall(
        rf'<span class="tag ?([a-z]*)">[^<]*{re.escape(argument)}', page
    )
    return found


@pytest.mark.parametrize(
    ("ended", "tag"),
    [
        ("sent", "ok"),
        ("failed", "bad"),
        ("cancelled", "bad"),
        ("unknown", "warn"),
        ("gone", "warn"),
        ("something new", "warn"),
        (None, "warn"),
    ],
)
def test_a_forward_is_coloured_by_how_it_ended(
    client: TestClient, tmp_path: Path, ended: str | None, tag: str
) -> None:
    with Store.open(tmp_path / "counting" / "counting.db") as store:
        row = store.add_action(
            REF,
            action="send_forward",
            argument=TARGET,
            before={},
            stage="full",
            executed=False,
            now=NOW,
        )
        store.mark_action_executed(row, made="job1")
        if ended is not None:
            store.end_action(row, ended)
        store.add_action(
            REF,
            action="add_keyword",
            argument="agent-bank",
            before=[],
            stage="full",
            executed=True,
            now=NOW,
        )
    signed_in(client)

    page = client.get("/agents/counting").text

    assert _tag_of(page, TARGET) == tag
    assert _tag_of(page, "agent-bank") == "ok"


def test_a_forward_not_carried_out_has_no_colour(
    client: TestClient, tmp_path: Path
) -> None:
    with Store.open(tmp_path / "counting" / "counting.db") as store:
        store.add_action(
            REF,
            action="send_forward",
            argument=TARGET,
            before={},
            stage="shadow",
            executed=False,
            now=NOW,
        )
    signed_in(client)

    page = client.get("/agents/counting").text

    assert _tag_of(page, TARGET) == ""
