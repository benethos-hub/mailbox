"""A user's description under its name in the table of Users, on a
phone 390 px wide: cut to its line, it wraps in the cell and leaves the
table as wide as it is without one."""

from __future__ import annotations

from playwright.sync_api import Browser

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings

from ..conftest import ADMIN
from .conftest import apart, violations
from .phone_helpers import PHONE, opened

LONG = "Answers the mail of the night shift for the whole team " * 4
WIDTH = "() => document.querySelector('main table').getBoundingClientRect().width"


def _users(services: Services, description: str | None) -> None:
    for name in ("night", "day"):
        found = services.users.list_users(ADMIN, name=name)
        if found:
            services.users.update_user(
                ADMIN, found[0].id, description=description or ""
            )
        else:
            services.users.create_user(ADMIN, name, [], [], description=description)


def test_a_long_description_does_not_widen_the_table(
    browser: Browser, settings: Settings, services: Services
) -> None:
    with opened(browser, settings, services, PHONE) as (page, base, _):
        apart(_users, services, None)
        page.goto(f"{base}/ui/users")
        plain = page.evaluate(WIDTH)
        apart(_users, services, LONG.strip()[:200])
        page.goto(f"{base}/ui/users")
        line = page.locator("td.name .sub").first
        assert line.get_attribute("title") == LONG.strip()[:200]
        assert len(line.inner_text()) == 60
        assert abs(page.evaluate(WIDTH) - plain) < 1
        box = line.bounding_box()
        assert box is not None and box["x"] + box["width"] <= PHONE["width"]
        assert violations(page) == []
