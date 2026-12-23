"""The overview, the first page of the cockpit: what needs the owner, the
nearest day first, what failed, what was done, what is for the owner's
information, and the agents in one line, over the last seven days."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit import overview, views
from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.cockpit.overview import due_date
from benethos_mailbox_agents.errors import MailboxUnavailableError
from benethos_mailbox_agents.records import Headline, MessageRef, StepResult
from benethos_mailbox_agents.runtime.review import Headlines
from benethos_mailbox_agents.store import Store
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import NOW, PROFILE, SECRET, mailbox, newer, signed_in

SUMMARIZING = PROFILE.model_copy(update={"agent": "summarizing"})


def _ref(number: int) -> MessageRef:
    return MessageRef(account_id="acc1", message_id=f"m{number}")


def _summarized(
    folder: Path, cards: list[tuple[int, str, str | None, datetime]]
) -> Path:
    """A state of summarizing with a decision per card: its number, its
    label, its deadline, and when it was decided."""
    path = folder / "summarizing" / "summarizing.db"
    with Store.open(path) as store:
        store.set_profile(SUMMARIZING)
        for number, label, deadline, at in cards:
            fields = {"gist": f"gist {number}"}
            if deadline is not None:
                fields["deadline"] = deadline
            store.enqueue(_ref(number), at)
            store.add_step(
                _ref(number),
                StepResult(
                    step="decision",
                    prompt_version="v1",
                    model="m",
                    result={"label": label, "source": "model", "fields": fields},
                    at=at,
                ),
                "alias",
            )
            store.set_state(_ref(number), "done", at)
    return path


def _client(
    folder: Path,
    zone: str = "UTC",
    reader: object = None,
    now: datetime = NOW,
) -> TestClient:
    cockpit = Cockpit(
        places=(sources.Files(folder),),
        secret=SECRET,
        mailbox=reader,  # type: ignore[arg-type]
        now=lambda: now,
        zone=ZoneInfo(zone),
    )
    return signed_in(TestClient(make_app(cockpit), follow_redirects=False))


# -- what reads as a day ------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("2026-12-04", date(2026, 12, 4)),
        ("2026-12-04T17:00", date(2026, 12, 4)),
        ("2026-12-04 17:00", date(2026, 12, 4)),
        ("4.12.2026", date(2026, 12, 4)),
        (" 04.12.2026 ", date(2026, 12, 4)),
        ("4.12.", date(2026, 12, 4)),
        ("5.1.", date(2027, 1, 5)),
        ("20.11.", date(2026, 11, 20)),
        ("Friday", None),
        ("4 December 2026", None),
        ("by 4.12.", None),
        ("31.2.2026", None),
        ("2026-13-01", None),
        ("", None),
        (None, None),
    ],
)
def test_a_day_is_read_narrowly(text: str | None, found: date | None) -> None:
    assert due_date(text, date(2026, 11, 27)) == found


def test_29_february_without_a_year_is_the_next_one_that_has_it() -> None:
    assert due_date("29.2.", date(2027, 12, 10)) == date(2028, 2, 29)
    assert due_date("29.2.", date(2028, 2, 1)) == date(2028, 2, 29)
    # Neither the year of the decision nor the next has the day.
    assert due_date("29.2.", date(2026, 11, 27)) is None


# -- the page ---------------------------------------------------------------------


def test_needs_you_puts_the_nearest_day_first(tmp_path: Path) -> None:
    hour = timedelta(hours=1)
    _summarized(
        tmp_path,
        [
            (1, "asks", None, NOW - 5 * hour),
            (2, "asks", "Friday", NOW - 4 * hour),
            (3, "asks", "10.12.2026", NOW - 3 * hour),
            (4, "asks", "2026-11-30", NOW - 2 * hour),
            (5, "asks", "next week", NOW - 1 * hour),
            (6, "asks", "2026-11-20", NOW - 6 * hour),
            (7, "informs", None, NOW - 7 * hour),
        ],
    )
    page = _client(tmp_path).get("/").text
    needs, informs = page.split("For your information")

    order = [needs.index(f"m{n}<") for n in (6, 4, 3, 5, 2, 1)]
    assert order == sorted(order)
    assert needs.count("overdue") == 1
    assert "<dd>Friday</dd>" in needs
    assert "m7<" in informs and "m7<" not in needs
    assert '<details class="card">' in page


def test_a_card_of_six_days_ago_is_there_and_one_of_eight_is_not(
    tmp_path: Path,
) -> None:
    _summarized(
        tmp_path,
        [
            (1, "asks", None, NOW - timedelta(days=6, hours=11)),
            (2, "asks", None, NOW - timedelta(days=8)),
        ],
    )
    page = _client(tmp_path).get("/").text

    assert "from 2026-11-21 until now, UTC" in page
    assert "m1<" in page
    assert "m2<" not in page


def test_the_span_starts_at_midnight_in_the_zone(tmp_path: Path) -> None:
    # 22:30 UTC on 2026-11-20 is 23:30 in Berlin, the day before the span,
    # and 23:30 UTC is half past midnight there, its first hour.
    _summarized(
        tmp_path,
        [
            (1, "asks", None, datetime(2026, 11, 20, 22, 30, tzinfo=UTC)),
            (2, "asks", None, datetime(2026, 11, 20, 23, 30, tzinfo=UTC)),
        ],
    )
    page = _client(tmp_path, zone="Europe/Berlin").get("/").text

    assert "from 2026-11-21 until now, Europe/Berlin" in page
    assert "m2<" in page
    assert "m1<" not in page


def test_the_pages_name_the_time_they_count_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _summarized(tmp_path, [])
    monkeypatch.setattr(overview, "DAYS", 3)
    monkeypatch.setattr(views, "LABELS_SINCE", timedelta(hours=12))
    client = _client(tmp_path)

    first = client.get("/").text
    assert "The last 3 days, from" in first
    assert "in these 3 days, and nothing failed." in first
    assert "Nothing was carried out in these 3 days." in first
    agents = client.get("/agents").text
    assert "Decisions of the last 12 hours" in agents
    link = agents.partition('href="/agents/')[2].partition('"')[0]
    assert "Decisions, last 12 hours" in client.get(f"/agents/{link}").text


def test_nothing_to_show_says_so(tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    page = _client(tmp_path).get("/").text

    assert "Nothing needs you in these 7 days, and nothing failed." in page
    assert "Nothing was carried out in these 7 days." in page
    assert "For your information" not in page
    assert "0 running" in page


def test_the_service_away_shows_the_ids_and_says_so(tmp_path: Path) -> None:
    class _Away:
        async def headline(self, ref: MessageRef) -> Headline:
            raise MailboxUnavailableError("away")

        async def headlines(self, refs: list[MessageRef]) -> dict[MessageRef, Headline]:
            raise MailboxUnavailableError("away")

    @asynccontextmanager
    async def away() -> AsyncIterator[Headlines]:
        yield _Away()

    _summarized(tmp_path, [(1, "asks", None, NOW - timedelta(hours=1))])
    page = _client(tmp_path, reader=away).get("/").text

    assert "The mailbox service did not answer: the ids alone." in page
    assert ">m1</a>" in page


def test_a_subject_of_an_attacker_is_escaped(tmp_path: Path) -> None:
    _summarized(tmp_path, [(1, "asks", "<b>now</b>", NOW - timedelta(hours=1))])
    page = _client(tmp_path, reader=mailbox).get("/").text

    assert "Your invoice\\x1b[2J &lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "&lt;b&gt;now&lt;/b&gt;" in page
    assert "<script>" not in page
    assert "<b>now" not in page


def test_what_failed_and_an_unreadable_state_stand_under_needs_you(
    tmp_path: Path,
) -> None:
    path = _summarized(tmp_path, [(1, "asks", None, NOW - timedelta(hours=2))])
    with Store.open(path) as store:
        store.enqueue(_ref(9), NOW - timedelta(hours=1))
        store.set_state(_ref(9), "failed", NOW - timedelta(hours=1))
        row = store.add_action(
            _ref(1),
            action="send_forward",
            argument="bookkeeping@example.org",
            before=[],
            stage="full",
            executed=True,
            now=NOW - timedelta(hours=1),
        )
        store.end_action(row, "unknown")
    newer(tmp_path / "broken" / "broken.db")
    page = _client(tmp_path).get("/").text

    assert "What failed" in page
    linked = 'href="/agents/summarizing?state=failed#results">failed 1</a>'
    assert f'<a class="tag bad" {linked}' in page
    assert "/messages/" not in page.split("What failed", 1)[1].split("</ul>", 1)[0]
    assert "Send forward, unclear 1" in page
    # Its colour follows how it ended, as on the page of the instance.
    assert '<span class="tag warn">Send forward, unclear 1</span>' in page
    assert "unreadable" in page
    assert "bookkeeping@example.org" not in page
    # Unclear is no forward sent: it stands under what failed alone.
    assert "Forward sent" not in page


def test_done_counts_by_keyword_and_folder(tmp_path: Path) -> None:
    path = _summarized(tmp_path, [(1, "asks", None, NOW - timedelta(hours=2))])
    with Store.open(path) as store:
        for action, argument in (
            ("add_keyword", "agent-summarized"),
            ("add_keyword", "agent-summarized"),
            ("move_to_folder", "Archive/<i>2026</i>"),
            ("add_keyword", "agent-recorded-only"),
        ):
            store.add_action(
                _ref(1),
                action=action,
                argument=argument,
                before=[],
                stage="full",
                executed=argument != "agent-recorded-only",
                now=NOW - timedelta(hours=1),
            )
    page = _client(tmp_path).get("/").text
    done = page.split("<h2>Done</h2>")[1]

    assert "Keyword set</td>" in done and "agent-summarized</td>" in done
    assert '<td class="num">2</td>' in done
    assert "Archive/&lt;i&gt;2026&lt;/i&gt;" in done
    assert "agent-recorded-only" not in done


@pytest.mark.parametrize(("ended", "shown"), [("sent", True), ("failed", False)])
def test_a_forward_is_done_once_it_was_sent(
    tmp_path: Path, ended: str, shown: bool
) -> None:
    path = _summarized(tmp_path, [(1, "asks", None, NOW - timedelta(hours=2))])
    with Store.open(path) as store:
        row = store.add_action(
            _ref(1),
            action="send_forward",
            argument="bookkeeping@example.org",
            before=[],
            stage="full",
            executed=True,
            now=NOW - timedelta(hours=1),
        )
        store.end_action(row, ended)
    done = _client(tmp_path).get("/").text.split("<h2>Done</h2>")[1]

    assert ("Forward sent" in done) is shown


def test_a_forward_that_failed_stands_in_red_under_what_failed(
    tmp_path: Path,
) -> None:
    path = _summarized(tmp_path, [(1, "asks", None, NOW - timedelta(hours=2))])
    with Store.open(path) as store:
        row = store.add_action(
            _ref(1),
            action="send_forward",
            argument="bookkeeping@example.org",
            before=[],
            stage="full",
            executed=True,
            now=NOW - timedelta(hours=1),
        )
        store.end_action(row, "failed")
    page = _client(tmp_path).get("/").text

    assert '<span class="tag bad">Send forward, failed 1</span>' in page


def _held(folder: Path, cases: list[tuple[int, str, str, str | None]]) -> None:
    """A state of an agent without cards, with an action per case: its
    message, the action, its argument and why it was held."""
    with Store.open(folder / "sorting" / "sorting.db") as store:
        store.set_profile(PROFILE)
        for number, action, argument, held in cases:
            store.add_action(
                _ref(number),
                action=action,
                argument=argument,
                before=[],
                stage="full",
                executed=held is None,
                now=NOW - timedelta(hours=number),
                held=held,
            )


def test_what_waits_for_the_sender_check_says_so_first(tmp_path: Path) -> None:
    _held(
        tmp_path,
        [
            (1, "add_keyword", "agent-bank", "sender_check"),
            (2, "draft_forward", "inline:books@example.org", "sender_check"),
            (3, "add_keyword", "agent-held", "hold"),
            (4, "add_keyword", "agent-shadow", "stage"),
        ],
    )
    page = _client(tmp_path, reader=mailbox).get("/").text
    needs = page.split("<h2>Done</h2>")[0]
    held = needs.split("<h3>Held for the sender check</h3>")[1].split("</ul>")[0]
    rows = held.split("<li>")[1:]

    assert len(rows) == 2
    first = rows[0]
    assert first.index("sender check not passed") < first.index("Billing")
    assert first.index("Billing") < first.index("Your invoice")
    assert "Billing\\u202e &lt;billing@example.org&gt;" in first
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in first
    assert 'href="/agents/sorting/messages/acc1/m1"' in first
    assert '<span class="mono">agent-bank</span>' in first
    assert '<span class="mono">draft_forward</span>' in rows[1]
    assert "books@example.org" not in page
    assert "agent-held" not in needs and "agent-shadow" not in needs
    assert "<script>" not in page
    assert "Nothing needs you" not in page


def test_without_the_service_a_held_row_shows_the_ids(tmp_path: Path) -> None:
    _held(tmp_path, [(1, "hand_over", "bookkeeper", "sender_check")])
    page = _client(tmp_path).get("/").text

    assert (
        'sender check not passed</span>\n        <span title="acc1">acc1</span>,'
        in page
    )
    assert 'title="m1">m1</a>' in page
    assert '<span class="mono">hand_over</span>' in page
    assert "bookkeeper" not in page
    assert "Subject and sender are shown with a token" in page


def test_the_caps_say_what_they_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(overview, "DECISIONS", 4)
    monkeypatch.setattr(overview, "CARDS", 2)
    _summarized(
        tmp_path,
        [(n, "asks", None, NOW - timedelta(hours=n)) for n in range(1, 6)],
    )
    page = _client(tmp_path).get("/").text

    assert "The first 2 of 4, the nearest day first." in page
    assert "The newest 4 of 5 decisions of summarizing were read." in page
    assert "m1<" in page and "m3<" not in page


def test_many_newer_informs_never_push_out_what_needs_you(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(overview, "DECISIONS", 4)
    _summarized(
        tmp_path,
        [(1, "asks", "2026-12-01", NOW - timedelta(days=3))]
        + [(n, "informs", None, NOW - timedelta(hours=n)) for n in range(2, 7)],
    )
    page = _client(tmp_path).get("/").text
    needs_you = page[
        page.index("<h2>Needs you</h2>") : page.index("For your information")
    ]

    assert "m1<" in needs_you
    assert "Nothing needs you" not in page
    assert "The newest 4 of 6 decisions of summarizing were read." in page


def test_a_cut_is_never_called_calm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(overview, "DECISIONS", 2)
    path = _summarized(
        tmp_path,
        [(n, "informs", None, NOW - timedelta(hours=n)) for n in range(1, 4)],
    )
    # Held open as its writer holds it, the instance runs.
    with Store.open(path) as store:
        store.set_progress(NOW - timedelta(minutes=1))
        page = _client(tmp_path).get("/").text

    assert "What failed" not in page
    assert "Nothing needs you" not in page
    assert "The newest 2 of 3 decisions of summarizing were read." in page


def test_a_message_decided_again_is_one_card(tmp_path: Path) -> None:
    path = _summarized(tmp_path, [(1, "asks", "2026-12-01", NOW - timedelta(days=2))])
    with Store.open(path) as store:
        store.add_step(
            _ref(1),
            StepResult(
                step="decision",
                prompt_version="v2",
                model="m",
                result={
                    "label": "informs",
                    "source": "model",
                    "fields": {"gist": "v2"},
                },
                at=NOW - timedelta(days=1),
            ),
            "alias",
        )
    page = _client(tmp_path).get("/").text

    assert page.count("m1<") == 1
    assert "gist 1" not in page and ">v2<" in page
    needs_you = page[page.index("<h2>Needs you</h2>") : page.index("<h2>Done</h2>")]
    assert "m1<" not in needs_you


def test_informs_left_without_cards_are_still_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(overview, "CARDS", 2)
    _summarized(
        tmp_path,
        [(n, "asks", None, NOW - timedelta(hours=n)) for n in range(1, 4)]
        + [(4, "informs", None, NOW - timedelta(hours=4))],
    )
    page = _client(tmp_path).get("/").text

    assert "For your information" in page
    assert (
        "None of the 1 is shown: the cards of this page went to what needs you." in page
    )
    assert "m4<" not in page


def test_the_overview_needs_the_sign_in(client: TestClient) -> None:
    answer = client.get("/")

    assert answer.status_code == 303
    assert answer.headers["location"] == "/login"
