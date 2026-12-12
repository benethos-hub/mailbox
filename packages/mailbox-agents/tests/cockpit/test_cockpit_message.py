"""The page of a message: what it shows first, the decision in one
card, and its neighbours within the list it was opened from."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.cockpit.templates import short_id, short_subject
from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.store import Store
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import NOW, SECRET, filled, mailbox, signed_in

LONG_ID = "AAMkAGI2THVSAAA=0123456789abcdef"


def _client(folder: Path, *, named: bool) -> TestClient:
    cockpit = Cockpit(
        places=(sources.Files(folder),),
        secret=SECRET,
        mailbox=mailbox if named else None,
        now=lambda: NOW,
    )
    return TestClient(make_app(cockpit), follow_redirects=False)


def _facts(page: str) -> list[str]:
    """The names of the facts of the card "Message", in their order."""
    card = page.split("<h2>Message</h2>", 1)[1].split("</dl>", 1)[0]
    return re.findall(r"<dt>([^<]+)</dt>", card)


def test_sender_and_subject_come_first_and_the_ids_last(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db")
    with _client(tmp_path, named=True) as client:
        signed_in(client)
        page = client.get("/agents/counting/messages/acc1/m1").text

    assert _facts(page) == [
        "From",
        "Subject",
        "Taken up",
        "State",
        "Account",
        "Message",
    ]
    crumbs = page.split('class="sub crumbs"', 1)[1].split("</div>", 1)[0]
    assert 'aria-current="page" title="Your invoice' in crumbs
    assert ">Your invoice" in crumbs and ">m1<" not in crumbs
    assert "<title>Your invoice" in page


def test_without_a_token_the_crumbs_name_the_shortened_id(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db")
    with Store.open(tmp_path / "counting.db") as store:
        store.enqueue(MessageRef(account_id="acc1", message_id=LONG_ID), NOW)
    with _client(tmp_path, named=False) as client:
        signed_in(client)
        page = client.get(f"/agents/counting/messages/acc1/{LONG_ID}").text

    assert _facts(page) == ["Taken up", "State", "Account", "Message"]
    crumbs = page.split('class="sub crumbs"', 1)[1].split("</div>", 1)[0]
    assert (
        f'<span aria-current="page" title="{LONG_ID}">AAMkAGI2…abcdef</span>' in crumbs
    )
    assert f'<dd class="mono">{LONG_ID}</dd>' in page


def test_a_long_subject_and_a_long_id_are_cut() -> None:
    assert short_subject("a" * 60) == "a" * 60
    assert short_subject("word " * 20) == ("word " * 12).rstrip() + "…"
    assert len(short_subject("x" * 200)) == 60
    assert short_id("m" * 20) == "m" * 20
    assert short_id(LONG_ID) == "AAMkAGI2…abcdef"


def _card(page: str, heading: str) -> str:
    return page.split(f"<h2>{heading}</h2>", 1)[1].split("</section>", 1)[0]


def test_a_decision_of_the_rules_has_no_empty_rows(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db")
    ref = MessageRef(account_id="acc1", message_id="m2")
    with Store.open(tmp_path / "counting.db") as store:
        store.enqueue(ref, NOW)
        result = {"label": "other", "source": "baseline"}
        store.add_step(ref, StepResult(step="decision", result=result, at=NOW), "")
        store.set_state(ref, "done", NOW)
    with _client(tmp_path, named=False) as client:
        signed_in(client)
        page = client.get("/agents/counting/messages/acc1/m2").text

    names = re.findall(r"<dt>([^<]+)</dt>", _card(page, "Decision"))
    assert names == ["Label", "Decided by"]


def test_fields_and_evidence_stand_in_the_card_of_the_decision(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db", fields={"amount": "12.50"})
    with _client(tmp_path, named=False) as client:
        signed_in(client)
        page = client.get("/agents/counting/messages/acc1/m1").text

    decision = _card(page, "Decision")
    assert "<dt>amount</dt><dd>12.50</dd>" in decision
    assert "<th>Found in the mail</th>" in decision
    assert "<h2>Fields and details</h2>" not in page and "<h2>Evidence</h2>" not in page
    assert "<h2>Steps</h2>" in page and "<h2>Actions</h2>" in page
