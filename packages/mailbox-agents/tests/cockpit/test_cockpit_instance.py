"""The page of an instance: the folded profile, the counts that lead to
the list and the rows of the list."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import NOW, PROFILE, SECRET, filled, newer, signed_in


def _page(folder: Path, name: str) -> str:
    cockpit = Cockpit(
        places=(sources.Files(folder),), secret=SECRET, mailbox=None, now=lambda: NOW
    )
    with TestClient(make_app(cockpit), follow_redirects=False) as client:
        signed_in(client)
        answer = client.get(f"/agents/{name}")
    assert answer.status_code == 200
    return answer.text


def test_the_profile_is_folded_and_its_summary_names_agent_stage_and_state(
    tmp_path: Path,
) -> None:
    filled(tmp_path / "counting.db")

    page = _page(tmp_path, "counting")

    folded = re.search(
        r"<details class=\"card\"( open)?>\s*<summary[^>]*>(.*?)</summary>", page, re.S
    )
    assert folded is not None and folded[1] is None
    summary = folded[2]
    assert "<h2>Profile</h2>" in summary
    assert f"{PROFILE.agent}, {PROFILE.stage}" in summary
    assert re.search(r'<span class="tag [a-z]*">stopped</span>', summary)
    assert (
        '<dl class="facts">' in page.split("</summary>", 1)[1].split("</details>", 1)[0]
    )


def test_a_notice_of_the_profile_is_never_folded(tmp_path: Path) -> None:
    newer(tmp_path / "future.db")
    filled(tmp_path / "fresh.db", profile=None)

    future = _page(tmp_path, "future")
    fresh = _page(tmp_path, "fresh")

    assert "<details" not in future and "<details" not in fresh
    assert 'class="notice err" role="alert"' in future
    assert "No profile yet" in fresh
