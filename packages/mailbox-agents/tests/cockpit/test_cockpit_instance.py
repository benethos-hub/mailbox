"""The page of an instance: the folded profile, the counts that lead to
the list and the rows of the list."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.store import Store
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


def test_a_count_of_messages_leads_to_the_list_of_its_state(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db")
    with Store.open(tmp_path / "counting.db") as store:
        for number in (2, 3):
            ref = MessageRef(account_id="acc1", message_id=f"m{number}")
            store.enqueue(ref, NOW)
            store.set_state(ref, "failed", NOW)
    cockpit = Cockpit(
        places=(sources.Files(tmp_path),), secret=SECRET, mailbox=None, now=lambda: NOW
    )
    with TestClient(make_app(cockpit), follow_redirects=False) as client:
        signed_in(client)
        page = client.get("/agents/counting").text
        listed = client.get("/agents/counting?state=failed").text

    counts = page.split("<dt>Messages</dt>", 1)[1].split("</dd>", 1)[0]
    assert (
        '<a class="tag" href="/agents/counting?state=failed#results">failed 2</a>'
        in counts
    )
    assert (
        '<a class="tag" href="/agents/counting?state=done#results">done 1</a>' in counts
    )
    assert "pending" not in counts
    assert ">2 matches<" in listed
    labels = page.split("<dt>Decisions, last 24 hours</dt>", 1)[1].split("</dd>", 1)[0]
    assert "<a " not in labels and 'class="tag"' in labels


def _decided(
    store: Store, number: int, label: str, state: str, baseline: str | None = None
) -> None:
    ref = MessageRef(account_id="acc1", message_id=f"m{number}")
    store.enqueue(ref, NOW)
    steps = [("decision", label)] + (
        [] if baseline is None else [("baseline", baseline)]
    )
    for step, value in steps:
        result = {"label": value, "source": "baseline"}
        store.add_step(ref, StepResult(step=step, result=result, at=NOW), "alias")
    store.set_state(ref, state, NOW)


def _rows(page: str) -> dict[str, str]:
    """The cell of the decision of each row, by message id."""
    body = page.split("<tbody>")[-1].split("</tbody>", 1)[0]
    found = {}
    for row in body.split("<tr>")[1:]:
        named = re.search(r"/messages/acc1/(m\d+)\"", row)
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        assert named is not None
        found[named[1]] = cells[2]
    return found


def test_a_row_shows_the_state_and_the_baseline_only_where_they_differ(
    tmp_path: Path,
) -> None:
    filled(tmp_path / "counting.db")
    with Store.open(tmp_path / "counting.db") as store:
        _decided(store, 2, "other", "done", baseline="other")
        _decided(store, 3, "invoice", "done", baseline="other")
        _decided(store, 4, "other", "failed")
        _decided(store, 5, "other", "decided")

    page = _page(tmp_path, "counting")
    rows = _rows(page)

    head = page.split("<thead>")[-1].split("</thead>", 1)[0]
    assert ">State<" not in head and ">Baseline<" not in head
    assert "<th>Taken up</th>" in head
    assert '<span class="tag' not in rows["m2"] and "The rules alone" not in rows["m2"]
    assert '<span class="sub">The rules alone: other</span>' in rows["m3"]
    assert '<span class="tag bad">failed</span>' in rows["m4"]
    assert '<span class="tag ">decided</span>' in rows["m5"]


def test_a_filter_without_a_choice_is_left_out_unless_it_is_chosen(
    tmp_path: Path,
) -> None:
    with Store.open(tmp_path / "quiet.db") as store:
        ref = MessageRef(account_id="acc1", message_id="m1")
        store.enqueue(ref, NOW)
    cockpit = Cockpit(
        places=(sources.Files(tmp_path),), secret=SECRET, mailbox=None, now=lambda: NOW
    )
    with TestClient(make_app(cockpit), follow_redirects=False) as client:
        signed_in(client)
        plain = client.get("/agents/quiet").text
        chosen = client.get("/agents/quiet?keyword=-&by=model").text

    assert 'id="f-state"' in plain
    for field in ("f-keyword", "f-label", "f-by"):
        assert f'id="{field}"' not in plain
    assert 'id="f-keyword"' in chosen and 'id="f-by"' in chosen
    assert 'id="f-label"' not in chosen


def test_an_action_reads_in_words(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db", profile=None)
    with Store.open(tmp_path / "counting.db") as store:
        ref = MessageRef(account_id="acc1", message_id="m2")
        store.enqueue(ref, NOW)
        for action, executed, held in (
            ("add_keyword", True, None),
            ("add_keyword", False, "stage"),
            ("light_candle", False, None),
        ):
            store.add_action(
                ref,
                action=action,
                argument="agent-bank",
                before=[],
                stage="shadow",
                executed=executed,
                now=NOW,
                held=held,
            )

    row = _page(tmp_path, "counting").split('/messages/acc1/m2"', 1)[1]
    acts = row.split("</tr>", 1)[0]

    assert '<span class="tag ok">Keyword set agent-bank</span>' in acts
    planned = "Set keyword agent-bank, not carried out, by the stage"
    assert f'<span class="tag ">{planned}</span>' in acts
    assert '<span class="tag ">light_candle agent-bank, not carried out</span>' in acts


def test_no_page_shows_the_word_baseline_to_the_reader(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db")
    with Store.open(tmp_path / "counting.db") as store:
        _decided(store, 2, "invoice", "done", baseline="other")
    cockpit = Cockpit(
        places=(sources.Files(tmp_path),), secret=SECRET, mailbox=None, now=lambda: NOW
    )
    with TestClient(make_app(cockpit), follow_redirects=False) as client:
        signed_in(client)
        pages = [
            client.get(path).text
            for path in (
                "/",
                "/agents",
                "/agents/counting",
                "/agents/counting?by=baseline",
                "/agents/counting/messages/acc1/m2",
                "/days/2026-11-27",
            )
        ]

    for page in pages:
        shown = re.sub(r"<[^>]*>", " ", page)
        assert "baseline" not in shown.lower()
    assert "<dt>Decided by</dt><dd>the rules</dd>" in pages[4]
    assert "<dt>The rules alone</dt><dd>other</dd>" in pages[4]
    assert '<option value="baseline" selected>the rules</option>' in pages[3]


def test_an_open_item_and_a_long_id_link_their_message(tmp_path: Path) -> None:
    filled(tmp_path / "counting.db")
    long_id = "AAMkAGI2THVSAAA=0123456789abcdef"
    ref = MessageRef(account_id="acc1", message_id=long_id)
    with Store.open(tmp_path / "counting.db") as store:
        store.enqueue(ref, NOW)
        store.open_item(ref, None, NOW + timedelta(days=1), NOW)

    page = _page(tmp_path, "counting")

    items = page.split("<h2>Open items</h2>", 1)[1].split("</table>", 1)[0]
    address = "/agents/counting/messages/acc1/AAMkAGI2THVSAAA%3D0123456789abcdef"
    assert f'<a href="{address}" title="acc1 · {long_id}">' in items
    assert "acc1 · AAMkAGI2…abcdef</a>" in items
    rows = page.split("<tbody>")[-1]
    assert f'<a href="{address}" title="{long_id}">AAMkAGI2…abcdef</a>' in rows
    assert '<span class="sub" title="acc1">acc1</span>' in rows
