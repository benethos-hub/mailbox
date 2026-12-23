"""The result list of an instance narrowed by the address: each filter,
every value checked, the count and the pages."""

from __future__ import annotations

import base64
import html
import json
import re
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.cockpit.listing import NO_KEYWORD
from benethos_mailbox_agents.contract import KEYWORD_FORM
from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.store import Store
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import NOW, SECRET, filled, signed_in

# A keyword that needs escaping in an address and on a page.
ODD = 'agent-a&b <x> "y"'


def _ref(number: int) -> MessageRef:
    return MessageRef(account_id="acc1", message_id=f"m{number}")


def _many(path: Path) -> Path:
    """The state file of :func:`filled` (m1, done, invoice by the model,
    agent-counted) with m2 to m6 taken up after it: m2 and m3 with the
    keyword :data:`ODD`, decided by the rules as other, m4 decided
    without a keyword, m5 failed, m6 pending."""
    filled(path)
    with Store.open(path) as store:
        for number in range(2, 7):
            store.enqueue(_ref(number), NOW - timedelta(minutes=4 - number / 10))
        for number in (2, 3, 4):
            store.add_step(
                _ref(number),
                StepResult(
                    step="decision",
                    result={"label": "other", "source": "baseline"},
                    at=NOW,
                ),
                "alias",
            )
            store.set_state(_ref(number), "decided", NOW)
        for number in (2, 3):
            store.add_action(
                _ref(number),
                action="add_keyword",
                argument=ODD,
                before=[],
                stage="shadow",
                executed=False,
                now=NOW,
            )
        store.set_state(_ref(5), "failed", NOW)
    return path


@pytest.fixture
def lister(tmp_path: Path) -> Iterator[TestClient]:
    _many(tmp_path / "counting.db")
    cockpit = Cockpit(
        places=(sources.Files(tmp_path),), secret=SECRET, mailbox=None, now=lambda: NOW
    )
    with TestClient(make_app(cockpit), follow_redirects=False) as client:
        signed_in(client)
        yield client


def _shown(page: str) -> list[str]:
    """The message ids of the rows, in their order."""
    return re.findall(r'/messages/acc1/(m\d+)[?"]', page)


@pytest.mark.parametrize(
    ("query", "rows"),
    [
        ("", ["m6", "m5", "m4", "m3", "m2", "m1"]),
        ("?state=decided", ["m4", "m3", "m2"]),
        ("?keyword=agent-counted", ["m1"]),
        ("?keyword=-", ["m4"]),
        ("?label=invoice", ["m1"]),
        ("?by=baseline", ["m4", "m3", "m2"]),
        ("?by=model&label=invoice", ["m1"]),
        ("?state=&keyword=&label=&by=", ["m6", "m5", "m4", "m3", "m2", "m1"]),
    ],
)
def test_each_filter_narrows_the_list(
    lister: TestClient, query: str, rows: list[str]
) -> None:
    page = lister.get(f"/agents/counting{query}")

    assert page.status_code == 200
    assert _shown(page.text) == rows
    assert f">{len(rows)} match" in page.text


def _position(created: str) -> str:
    """A position token as the cockpit writes one, for any time."""
    raw = json.dumps([created, "a", "m"]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


@pytest.mark.parametrize(
    "query",
    [
        "?keyword=agent-none",
        "?label=none",
        "?by=someone",
        "?keyword=--",
        "?before=not-a-position",
        "?before=WyJ4Il0",
        # Times UTC cannot write once their offset is taken off.
        f"?before={_position('0001-01-01T00:00:00+05:00')}",
        f"?before={_position('9999-12-31T23:59:59-05:00')}",
        f"?before={base64.urlsafe_b64encode(b'[' * 20_000).decode()}",
    ],
    ids=lambda query: query[:30],
)
def test_a_value_that_does_not_fit_is_refused(lister: TestClient, query: str) -> None:
    answer = lister.get(f"/agents/counting{query}")

    assert answer.status_code == 400
    assert "agent-none" not in answer.text and "someone" not in answer.text


def test_the_choices_show_a_keyword_and_a_label_escaped(tmp_path: Path) -> None:
    """A state on a server can hold anything: a choice reads as every
    other value of a state, its value stays as the state keeps it."""
    label = "lab\x1b[2J\u202eel"
    keyword = "agent-\u202ekw\x07"
    path = filled(tmp_path / "odd.db")
    with Store.open(path) as store:
        store.add_step(
            _ref(1),
            StepResult(step="decision", result={"label": label}, at=NOW),
            "alias",
        )
        store.add_action(
            _ref(1),
            action="add_keyword",
            argument=keyword,
            before=[],
            stage="shadow",
            executed=False,
            now=NOW,
        )
    cockpit = Cockpit(
        places=(sources.Files(tmp_path),), secret=SECRET, mailbox=None, now=lambda: NOW
    )
    with TestClient(make_app(cockpit), follow_redirects=False) as client:
        signed_in(client)
        page = client.get("/agents/odd").text
        chosen = client.get("/agents/odd", params={"label": label})

    form = page.split('id="f-keyword"', 1)[1].split("</form>", 1)[0]
    assert "lab\\x1b[2J\\u202eel (" in form and "agent-\\u202ekw\\x07 (" in form
    assert label + " (" not in form and keyword + " (" not in form
    assert chosen.status_code == 200 and _shown(chosen.text) == ["m1"]


def test_older_leads_to_the_next_rows_and_keeps_the_filter(lister: TestClient) -> None:
    first = lister.get("/agents/counting?state=decided&limit=2").text
    older = re.search(r'href="([^"]+)">Older<', first)
    assert older is not None and "Newest<" not in first
    link = html.unescape(older[1])
    assert "state=decided" in link and "limit=2" in link

    second = lister.get(link).text

    assert _shown(first) == ["m4", "m3"]
    assert _shown(second) == ["m2"]
    assert "Older<" not in second
    newest = re.search(r'href="([^"]+)">Newest<', second)
    assert newest is not None
    assert _shown(lister.get(html.unescape(newest[1])).text) == ["m4", "m3"]


def test_a_keyword_that_needs_escaping_is_escaped(lister: TestClient) -> None:
    page = lister.get("/agents/counting", params={"keyword": ODD, "limit": 1}).text

    assert _shown(page) == ["m3"]
    assert ODD not in page
    assert "agent-a&amp;b &lt;x&gt; &#34;y&#34; (2)</option>" in page
    older = re.search(r'href="([^"]+)">Older<', page)
    assert older is not None
    assert "keyword=agent-a%26b+%3Cx%3E+%22y%22" in html.unescape(older[1])
    assert _shown(lister.get(html.unescape(older[1])).text) == ["m2"]


def test_nothing_matching_is_named_so(lister: TestClient) -> None:
    page = lister.get("/agents/counting?state=skipped").text

    assert "Nothing matches these filters." in page
    assert ">0 matches<" in page


def test_the_form_and_the_pages_lead_to_the_results(lister: TestClient) -> None:
    first = lister.get("/agents/counting?state=decided&limit=2").text
    older = re.search(r'href="([^"]+)">Older<', first)
    assert older is not None
    link = html.unescape(older[1])
    second = lister.get(link).text
    newest = re.search(r'href="([^"]+)">Newest<', second)
    assert newest is not None

    assert '<section class="card" id="results">' in first
    assert 'action="/agents/counting#results"' in first
    assert 'href="/agents/counting#results">Clear filters<' in first
    for address in (link, html.unescape(newest[1])):
        query, _, fragment = address.partition("#")
        assert fragment == "results"
        assert "state=decided" in query and "limit=2" in query


def test_without_a_keyword_is_a_choice_with_its_count(lister: TestClient) -> None:
    page = lister.get("/agents/counting").text
    chosen = lister.get("/agents/counting?keyword=-&limit=1").text
    older = re.search(r'href="([^"]+)">Older<', chosen)

    assert KEYWORD_FORM.fullmatch(NO_KEYWORD) is None
    assert '<option value="">any keyword</option>\n' in page
    assert '<option value="-">without a keyword (1)</option>' in page
    assert '<option value="-" selected>without a keyword (1)</option>' in chosen
    assert 'name="no_keyword"' not in page
    assert older is None and _shown(chosen) == ["m4"]


def test_older_keeps_the_choice_without_a_keyword(
    lister: TestClient, tmp_path: Path
) -> None:
    with Store.open(tmp_path / "counting.db") as store:
        store.enqueue(_ref(7), NOW)
        store.add_step(
            _ref(7),
            StepResult(step="decision", result={"label": "other"}, at=NOW),
            "alias",
        )
        store.set_state(_ref(7), "decided", NOW)

    first = lister.get("/agents/counting?keyword=-&limit=1").text
    older = re.search(r'href="([^"]+)">Older<', first)
    assert older is not None
    link = html.unescape(older[1])

    assert "keyword=-" in link and "no_keyword" not in link
    assert _shown(first) == ["m7"]
    assert _shown(lister.get(link).text) == ["m4"]
    assert ">2 matches<" in first


def test_the_old_parameter_no_longer_narrows(lister: TestClient) -> None:
    page = lister.get("/agents/counting?no_keyword=1")

    assert page.status_code == 200
    assert _shown(page.text) == ["m6", "m5", "m4", "m3", "m2", "m1"]


def test_where_one_is_in_the_list_stands_above_and_below_it(
    lister: TestClient,
) -> None:
    paged = lister.get("/agents/counting?limit=2").text
    whole = lister.get("/agents/counting").text

    assert paged.count(">2 of 6 shown<") == 2
    assert paged.count(">Older</a>") == 2
    assert paged.index(">Older</a>") < paged.index("<table>")
    assert " shown<" not in whole and "Older<" not in whole


def test_clear_filters_stands_only_while_a_filter_is_set(lister: TestClient) -> None:
    plain = lister.get("/agents/counting?limit=2").text
    narrowed = lister.get("/agents/counting?label=invoice").text

    assert "Clear filters" not in plain and ">all<" not in plain
    assert (
        '<a class="btn small ghost" href="/agents/counting#results">Clear filters</a>'
        in narrowed
    )
