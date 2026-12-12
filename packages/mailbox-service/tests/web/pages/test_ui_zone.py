"""The time zone of a request to the UI: the one the user chose, else the
one the browser names in its cookie, else UTC. The foot of every page
names it."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.web.pages.zone import COOKIE


def _admin_id(services: Services) -> str:
    return next(u.id for u in services.repositories.users.list() if u.name == "admin")


def _foot(ui: TestClient) -> str:
    page = ui.get("/ui").text
    return page[page.index("<footer>") : page.index("</footer>")]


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
