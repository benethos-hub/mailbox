"""Every mark that is not plain by itself carries a tooltip in a few
words (ui/look.md, Tooltips): what an account can do, where a setting
comes from, a right in plain words, a user of the API alone, the dot of
unread mail."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.web.pages.routes.accounts import CAN
from benethos_mailbox_service.web.pages.words import RIGHTS_ON_AN_ACCOUNT

from ...conftest import ADMIN, browser_user
from ...ui_helpers import sign_in


def _tags(page: str) -> dict[str, str | None]:
    """Each tag of the page by its word, with its tooltip if any."""
    found: dict[str, str | None] = {}
    for attrs, word in re.findall(
        r'<span class="tag[^"]*"([^>]*)>([^<]+)</span>', page
    ):
        tip = re.search(r'title="([^"]*)"', attrs)
        found[word.strip()] = tip.group(1) if tip else None
    return found


def test_what_an_account_can_do_says_itself(ui: TestClient, account_id: str) -> None:
    assert all(word and tip for word, tip in CAN.values())
    tags = _tags(ui.get(f"/ui/accounts/{account_id}").text)
    shown = [word for word, _ in CAN.values() if word in tags]
    assert shown
    assert all(tags[word] == dict(CAN.values())[word] for word in shown)


def test_where_a_setting_comes_from_says_itself(ui: TestClient) -> None:
    tags = _tags(ui.get("/ui/settings").text)
    assert tags["default"] == "Not set anywhere: the value of the service"
    assert tags["read at the start"] == "A change holds after a restart"


def test_a_right_says_what_it_gives(
    ui: TestClient, services: Services, account_id: str
) -> None:
    ui.cookies.clear()
    sign_in(
        ui,
        *browser_user(
            services,
            Grant(accounts=[account_id], allow=["mail.read", "drafts"]),
            service=["metrics"],
        ),
    )
    tags = _tags(ui.get("/ui").text)
    assert tags["mail.read"] == RIGHTS_ON_AN_ACCOUNT["mail.read"]
    assert tags["drafts"] == RIGHTS_ON_AN_ACCOUNT["drafts"]
    assert tags["metrics"] == "read the figures for a monitor"


def test_a_user_of_the_api_alone_says_so(ui: TestClient, services: Services) -> None:
    services.users.create_user(ADMIN, "script", [], [])
    tags = _tags(ui.get("/ui/users").text)
    assert tags["API only"] == "Signs in with tokens, never to the UI"


def test_the_dot_of_unread_mail_says_so(ui: TestClient, account_id: str) -> None:
    page = ui.get(f"/ui/accounts/{account_id}/mail").text
    assert '<span class="unread-dot" aria-hidden="true" title="Unread"></span>' in page
