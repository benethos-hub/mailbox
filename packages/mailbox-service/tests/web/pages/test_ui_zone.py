"""The time zone of a request to the UI: the one the user chose, else the
one the browser names in its cookie, else UTC. The foot of every page
names it."""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import FormData

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import OutboxJob, SendFilter
from benethos_mailbox_service.web.pages.filters import FilterBar, records_filter
from benethos_mailbox_service.web.pages.mailform import (
    ComposeError,
    queued_text,
    send_at_of,
)
from benethos_mailbox_service.web.pages.zone import COOKIE

from ...conftest import memory_of
from ...ui_helpers import post


def _admin_id(services: Services) -> str:
    return next(u.id for u in services.repositories.users.list() if u.name == "admin")


def _foot(ui: TestClient) -> str:
    """The words of the foot, without its link."""
    page = ui.get("/ui").text
    return re.sub(
        r"<[^>]+>", "", page[page.index("<footer>") : page.index("</footer>")]
    )


def test_without_a_choice_or_a_cookie_the_times_are_in_utc(ui: TestClient) -> None:
    assert "Times in UTC" in _foot(ui)


def test_the_browser_names_its_zone_in_a_cookie(ui: TestClient) -> None:
    ui.cookies.set(COOKIE, "America/St_Johns", path="/ui")
    assert "Times in America/St_Johns" in _foot(ui)


def test_the_zone_the_user_chose_comes_before_the_browser_s(
    ui: TestClient, services: Services
) -> None:
    ui.cookies.set(COOKIE, "America/St_Johns", path="/ui")
    services.repositories.users.set_zone(_admin_id(services), "Asia/Kathmandu")
    assert "Times in Asia/Kathmandu" in _foot(ui)


@pytest.mark.parametrize(
    "name", ["Mars/Olympus", "../../etc/passwd", "Europe/Berlin" + "x" * 80, " "]
)
def test_a_cookie_with_no_zone_of_the_data_is_utc(ui: TestClient, name: str) -> None:
    ui.cookies.set(COOKIE, name, path="/ui")
    assert "Times in UTC" in _foot(ui)


def test_the_page_s_own_script_writes_the_cookie(ui: TestClient) -> None:
    script = ui.get("/ui/static/js/early.js").text
    assert f'"{COOKIE}=' in script and "resolvedOptions().timeZone" in script
    assert "SameSite=Lax" in script and "Path=/ui" in script
    assert 'src="/ui/static/js/early.js"' in ui.get("/ui/login").text


# --- every time a page shows and reads ------------------------------------------------

BERLIN = ZoneInfo("Europe/Berlin")


def test_times_are_shown_in_the_zone_on_both_sides_of_a_clock_change(
    ui: TestClient, services: Services
) -> None:
    ui.cookies.set(COOKIE, "Europe/Berlin", path="/ui")
    made = post(
        ui,
        "/ui/users",
        {
            "name": "seasons",
            "grants": "2",
            "g0_accounts": "*",
            "g0_allow": "mail.read",
            "g0_expires": "2099-01-15T09:00",
            "g1_accounts": "*",
            "g1_allow": "drafts",
            "g1_expires": "2099-07-15T09:00",
        },
    )
    assert "seasons created" in made.text
    user = services.auth.user_named("seasons")
    assert user is not None
    page = ui.get(f"/ui/users/{user.id}").text
    assert "until</span> 2099-01-15 09:00 CET" in page
    assert "until</span> 2099-07-15 09:00 CEST" in page
    assert 'name="g1_expires" type="datetime-local" value="2099-07-15T09:00"' in page


def test_valid_until_is_read_in_the_zone(ui: TestClient, services: Services) -> None:
    ui.cookies.set(COOKIE, "Asia/Kathmandu", path="/ui")
    post(
        ui,
        "/ui/users",
        {
            "name": "nepal",
            "grants": "1",
            "g0_accounts": "*",
            "g0_allow": "mail.read",
            "g0_expires": "2099-12-31T18:30",
        },
    )
    user = services.auth.user_named("nepal")
    assert user is not None
    assert user.grants[0].expires_at == datetime(2099, 12, 31, 12, 45, tzinfo=UTC)


def test_a_valid_until_the_zone_skips_is_refused(ui: TestClient) -> None:
    ui.cookies.set(COOKIE, "Europe/Berlin", path="/ui")
    page = post(
        ui,
        "/ui/users",
        {
            "name": "skipped",
            "grants": "1",
            "g0_accounts": "*",
            "g0_allow": "mail.read",
            "g0_expires": "2099-03-29T02:30",
        },
    ).text
    assert "Grant 1: valid until 2099-03-29 02:30 does not exist" in html.unescape(page)


def test_send_at_is_read_in_the_zone_and_named_in_the_outbox_message() -> None:
    form = FormData([("send_at", "2026-10-07T18:30")])
    found = send_at_of(form, ZoneInfo("America/St_Johns"))
    assert found == datetime(2026, 10, 7, 21, 0, tzinfo=UTC)
    assert send_at_of(FormData([("send_at", "")]), BERLIN) is None
    with pytest.raises(ComposeError, match="Send at: not a date and time"):
        send_at_of(FormData([("send_at", "tomorrow")]), BERLIN)
    with pytest.raises(ComposeError, match="does not exist in this time zone"):
        send_at_of(FormData([("send_at", "2026-03-29T02:30")]), BERLIN)
    job = OutboxJob.model_construct(send_at=datetime(2026, 10, 7, 16, 30, tzinfo=UTC))
    assert "for 2026-10-07 18:30 CEST." in queued_text(job, BERLIN)


def test_a_day_of_a_filter_starts_at_midnight_in_the_zone() -> None:
    bar = FilterBar(
        action="/ui/sends",
        search=None,
        fields=(),
        keep=(),
        values={"after": ["2026-10-07"], "before": ["2026-12-07"]},
    )
    found = records_filter(SendFilter, bar, "outcome", zone=BERLIN)
    assert found is not None
    assert found.after == datetime(2026, 10, 6, 22, 0, tzinfo=UTC)
    assert found.before == datetime(2026, 12, 6, 23, 0, tzinfo=UTC)


def test_the_hints_name_the_zone(ui: TestClient, account_id: str) -> None:
    ui.cookies.set(COOKIE, "Europe/Berlin", path="/ui")
    assert (
        "In Europe/Berlin, at most 30 days ahead"
        in ui.get(f"/ui/accounts/{account_id}/compose").text
    )
    assert (
        "Times are in Europe/Berlin."
        in ui.get(f"/ui/accounts/{account_id}/outbox").text
    )
    assert '<span class="hint">In Europe/Berlin. Empty' in ui.get("/ui/users/new").text


# --- times at the ends of the calendar ------------------------------------------------


def test_a_mail_at_the_end_of_the_calendar_shows_east_of_utc(
    ui: TestClient, services: Services, account_id: str
) -> None:
    """23:30 UTC on the last day is past the calendar in Berlin: the
    lists and the page show it in UTC."""
    memory = memory_of(services, account_id)
    message = next(m for m in memory.messages if m.id == "m3")
    message.date = datetime(9999, 12, 31, 23, 30, tzinfo=UTC)
    ui.cookies.set(COOKIE, "Europe/Berlin", path="/ui")
    for address in (
        f"/ui/accounts/{account_id}/mail",
        "/ui/mail",
        f"/ui/accounts/{account_id}/mail/m3",
    ):
        answer = ui.get(address)
        assert answer.status_code == 200, address
    assert "9999-12-31 23:30 UTC" in ui.get(f"/ui/accounts/{account_id}/mail/m3").text


def test_a_grant_valid_to_the_end_of_the_calendar_shows_east_of_utc(
    ui: TestClient, services: Services
) -> None:
    post(
        ui,
        "/ui/users",
        {
            "name": "forever",
            "grants": "1",
            "g0_accounts": "*",
            "g0_allow": "mail.read",
            "g0_expires": "9999-12-31T23:59",
        },
    )
    user = services.auth.user_named("forever")
    assert user is not None
    ui.cookies.set(COOKIE, "Europe/Berlin", path="/ui")
    assert ui.get("/ui/users").status_code == 200
    page = ui.get(f"/ui/users/{user.id}")
    assert page.status_code == 200
    assert "until</span> 9999-12-31 23:59 UTC" in page.text


def test_a_time_typed_past_the_calendar_is_refused_on_the_form(ui: TestClient) -> None:
    ui.cookies.set(COOKIE, "America/New_York", path="/ui")
    page = post(
        ui,
        "/ui/users",
        {
            "name": "beyond",
            "grants": "1",
            "g0_accounts": "*",
            "g0_allow": "mail.read",
            "g0_expires": "9999-12-31T23:59",
        },
    )
    assert page.status_code == 400
    assert "Grant 1: valid until must be a date and a time." in html.unescape(page.text)


def test_a_filter_day_before_the_calendar_is_refused_on_the_page(
    ui: TestClient,
) -> None:
    ui.cookies.set(COOKIE, "Asia/Tokyo", path="/ui")
    answer = ui.get("/ui/audit", params={"after": "0001-01-01"})
    assert answer.status_code == 200
    assert "Filter: not a date and time" in html.unescape(answer.text)


# --- the page where it is set ---------------------------------------------------------


def test_the_field_names_the_browser_s_zone_and_searches_every_name(
    ui: TestClient,
) -> None:
    ui.cookies.set(COOKIE, "America/St_Johns", path="/ui")
    page = ui.get("/ui/time-zone").text
    field = re.search(r'<input id="f-zone" name="zone" list="zone-names"[^>]*>', page)
    assert field is not None
    assert 'value=""' in field.group(0)
    assert 'placeholder="As this browser (America/St_Johns)"' in field.group(0)
    assert '<datalist id="zone-names">' in page and "<select" not in page
    assert page.index('<option value="Africa/Abidjan">') < page.index(
        '<option value="Europe/Berlin">'
    )


def test_the_foot_leads_to_the_tab_settings(ui: TestClient, services: Services) -> None:
    page = ui.get("/ui").text
    tab = f"/ui/users/{_admin_id(services)}?tab=settings"
    assert f'Times in <a href="{tab}">UTC</a>' in page


def test_a_choice_is_saved_and_named(ui: TestClient, services: Services) -> None:
    ui.cookies.set(COOKIE, "America/St_Johns", path="/ui")
    page = post(ui, "/ui/time-zone", {"zone": "Asia/Kathmandu"}).text
    assert "Times are now in Asia/Kathmandu." in page
    assert services.repositories.users.zone_of(_admin_id(services)) == "Asia/Kathmandu"
    assert 'list="zone-names" value="Asia/Kathmandu"' in page
    assert "Times in <a" in page and ">Asia/Kathmandu</a>" in page

    page = post(ui, "/ui/time-zone", {"zone": ""}).text
    assert "Times are now in America/St_Johns." in page
    assert services.repositories.users.zone_of(_admin_id(services)) is None


def test_an_unknown_zone_is_refused_on_the_page(
    ui: TestClient, services: Services
) -> None:
    page = post(ui, "/ui/time-zone", {"zone": "Mars/Olympus"}).text
    assert "A time zone is a name of the IANA database" in page
    assert 'aria-invalid="true" aria-describedby="e-zone"' in page
    assert services.repositories.users.zone_of(_admin_id(services)) is None


def test_signed_out_the_page_asks_for_the_sign_in(app_client: TestClient) -> None:
    answer = app_client.get("/ui/time-zone", follow_redirects=False)
    assert answer.status_code == 303
    assert answer.headers["location"].startswith("/ui/login")
    refused = app_client.post(
        "/ui/time-zone", data={"zone": "Europe/Berlin"}, follow_redirects=False
    )
    assert refused.status_code in (303, 403)


# --- the short dates of the mail lists ------------------------------------------------


@pytest.mark.parametrize(
    ("at", "shown"),
    [
        (datetime(2026, 12, 12, 9, 5, tzinfo=UTC), "10:05"),
        (datetime(2026, 12, 11, 23, 30, tzinfo=UTC), "00:30"),
        (datetime(2026, 3, 1, 12, 0, tzinfo=UTC), "1 Mar"),
        (datetime(2025, 12, 31, 12, 0, tzinfo=UTC), "31 Dec 2025"),
    ],
)
def test_a_mail_list_shows_a_short_date_in_the_zone(
    monkeypatch: pytest.MonkeyPatch, at: datetime, shown: str
) -> None:
    """Today the time alone, this year day and month, older with the
    year: in Berlin, where 23:30 UTC of the 11th is already the 12th."""
    from benethos_mailbox_service.web.pages import templates

    monkeypatch.setattr(
        templates, "utc_now", lambda: datetime(2026, 12, 12, 15, 0, tzinfo=UTC)
    )
    zone = templates._ZONE.set(BERLIN)
    try:
        found = templates.short_date(at)
    finally:
        templates._ZONE.reset(zone)
    assert found == shown


def test_the_mail_list_shows_the_whole_time_as_the_title(
    ui: TestClient, account_id: str
) -> None:
    page = ui.get(f"/ui/accounts/{account_id}/mail").text
    cells = re.findall(r'<td class="date" title="([^"]+)">([^<]+)</td>', page)
    assert cells
    for title, short in cells:
        assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d UTC", title)
        assert len(short) < len(title)
