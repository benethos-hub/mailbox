"""The cockpit's time zone: a day starts at midnight there, today is
today there, and a time is shown in it."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from benethos_mailbox_agents.cockpit import days
from benethos_mailbox_agents.cockpit.app import Cockpit, make_app
from benethos_mailbox_agents.records import StepResult
from benethos_mailbox_agents.store import Store
from benethos_mailbox_agents.store import instances as sources

from .cockpit_helpers import PROFILE, REF, SECRET, signed_in

BERLIN = ZoneInfo("Europe/Berlin")
# Half past eleven at night in UTC: half past midnight in Berlin.
LATE = datetime(2026, 11, 26, 23, 30, tzinfo=UTC)


def _decided_at(folder: Path, at: datetime) -> None:
    with Store.open(folder / "counting" / "counting.db") as store:
        store.set_profile(PROFILE)
        store.enqueue(REF, at)
        store.add_step(
            REF,
            StepResult(
                step="decision",
                prompt_version="v1",
                model="reported-model",
                result={"label": "invoice", "source": "model"},
                at=at,
            ),
            "alias",
        )
        store.set_state(REF, "done", at)


def test_a_day_in_a_zone_starts_at_its_midnight() -> None:
    since, until = days.span(date(2026, 11, 27), BERLIN)

    assert since == datetime(2026, 11, 26, 23, 0, tzinfo=UTC)
    assert until == datetime(2026, 11, 27, 23, 0, tzinfo=UTC)
    assert days.span(date(2026, 11, 27), UTC) == (
        datetime(2026, 11, 27, tzinfo=UTC),
        datetime(2026, 11, 28, tzinfo=UTC),
    )


def test_a_day_of_a_clock_change_has_every_hour_once() -> None:
    spring = days.span(date(2026, 3, 29), BERLIN)
    autumn = days.span(date(2026, 10, 25), BERLIN)

    assert spring[1] - spring[0] == timedelta(hours=23)
    assert autumn[1] - autumn[0] == timedelta(hours=25)
    for first in (date(2026, 3, 28), date(2026, 3, 29), date(2026, 10, 25)):
        assert days.span(first, BERLIN)[1] == days.span(first + days.ONE_DAY, BERLIN)[0]


async def test_a_decision_late_in_utc_lies_on_the_next_day_in_berlin(
    tmp_path: Path,
) -> None:
    _decided_at(tmp_path, LATE)
    files = sources.every((sources.Files(tmp_path),))
    now = LATE + timedelta(hours=1)

    on_the_day = await days.page(files, None, date(2026, 11, 27), now, BERLIN)
    before = await days.page(files, None, date(2026, 11, 26), now, BERLIN)
    in_utc = await days.page(files, None, date(2026, 11, 26), now)

    assert [row.decided for row in on_the_day.rows] == [1]
    assert [row.decided for row in before.rows] == [0]
    assert [row.decided for row in in_utc.rows] == [1]
    assert on_the_day.after is None


def test_today_and_the_times_are_the_zone_s(tmp_path: Path) -> None:
    _decided_at(tmp_path, LATE)
    cockpit = Cockpit(
        places=(sources.Files(tmp_path),),
        secret=SECRET,
        mailbox=None,
        now=lambda: LATE + timedelta(minutes=5),
        zone=BERLIN,
    )
    with TestClient(make_app(cockpit), follow_redirects=False) as client:
        signed_in(client)

        assert client.get("/days").headers["location"] == "/days/2026-11-27"
        page = client.get("/days/2026-11-27").text
        instance = client.get("/agents/counting").text

    assert "The day 2026-11-27, Europe/Berlin" in page
    assert '2026-11-27<span class="sub">00:30 CET</span>' in instance
    assert "UTC" not in page


def test_the_start_of_the_worker_is_shown_in_the_zone(tmp_path: Path) -> None:
    _decided_at(tmp_path, LATE)
    cockpit = Cockpit(
        places=(sources.Files(tmp_path),),
        secret=SECRET,
        mailbox=None,
        now=lambda: LATE + timedelta(minutes=5),
        zone=BERLIN,
    )
    with TestClient(make_app(cockpit), follow_redirects=False) as client:
        signed_in(client)
        page = client.get("/agents/counting").text

    started = PROFILE.started.astimezone(BERLIN).strftime("%Y-%m-%d %H:%M %Z")
    assert f"<dt>Started</dt><dd>{started}</dd>" in page
    assert started.endswith(" CET")
