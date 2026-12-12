"""The overview of the cockpit when nothing needs the owner: a stopped
agent is named in the calm sentence and is no entry under what failed."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.records import MessageRef
from benethos_mailbox_agents.store import Store
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import NOW, SECRET, filled, signed_in


def _overview(folder: Path) -> str:
    cockpit = Cockpit(
        places=(sources.Files(folder),), secret=SECRET, mailbox=None, now=lambda: NOW
    )
    with TestClient(make_app(cockpit), follow_redirects=False) as client:
        signed_in(client)
        return client.get("/").text


def test_a_stopped_agent_alone_is_named_in_the_calm_sentence(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db")
    filled(tmp_path / "second.db")

    page = _overview(tmp_path)

    assert "What failed" not in page
    assert (
        "Nothing needs you in these 7 days, and nothing failed."
        ' <a href="/agents">2 agents are stopped.</a>'
    ) in page


def test_a_stopped_agent_with_failures_stands_with_them_alone(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db")
    ref = MessageRef(account_id="acc1", message_id="m2")
    with Store.open(tmp_path / "counting.db") as store:
        store.enqueue(ref, NOW - timedelta(hours=1))
        store.set_state(ref, "failed", NOW - timedelta(hours=1))

    page = _overview(tmp_path)

    failed = page.split("<h3>What failed</h3>", 1)[1].split("</ul>", 1)[0]
    assert 'href="/agents/counting?state=failed#results">failed 1</a>' in failed
    assert "stopped" not in failed
    assert "Nothing needs you" not in page
