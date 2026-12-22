"""What a user who may only read mail is not shown, since it could not
use it (UI.md 8 rule 3): the page Accounts, the column Sending, the
addresses to fetch files from."""

from __future__ import annotations

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant

from ...conftest import ADMIN, browser_user
from ...ui_helpers import sign_in


def _as(client: TestClient, services: Services, name: str, *grants: Grant) -> str:
    """The client signed in as a new user with ``grants``: its id."""
    client.cookies.clear()
    sign_in(client, *browser_user(services, *grants, name=name))
    [user] = services.users.list_users(ADMIN, name=name)
    return user.id


def _trail(page: str) -> str:
    start = page.index('aria-label="Breadcrumb"')
    return page[start : page.index("</nav>", start)]


def test_the_trail_of_a_reader_starts_at_the_overview(
    ui: TestClient, services: Services, account_id: str
) -> None:
    trail = _trail(ui.get(f"/ui/accounts/{account_id}/mail").text)
    assert '<a href="/ui/accounts">Accounts</a>' in trail
    _as(ui, services, "reader", Grant(accounts=[account_id], allow=["mail.read"]))
    for path in ("mail", "mail/m1"):
        trail = _trail(ui.get(f"/ui/accounts/{account_id}/{path}").text)
        assert '<a href="/ui">Overview</a>' in trail
        assert '/ui/accounts"' not in trail


def test_the_overview_shows_sending_only_to_a_user_who_sends(
    ui: TestClient, services: Services, account_id: str
) -> None:
    _as(ui, services, "reader", Grant(accounts=[account_id], allow=["mail.read"]))
    assert "<th>Sending</th>" not in ui.get("/ui").text
    _as(
        ui,
        services,
        "sender",
        Grant(accounts=[account_id], allow=["send"], recipients=["a@example.org"]),
    )
    assert "<th>Sending</th>" in ui.get("/ui").text


def test_the_addresses_to_fetch_from_are_left_out_for_a_reader(
    ui: TestClient, services: Services, account_id: str
) -> None:
    cards = ("Addresses to fetch files from", "Addresses of the installation")
    me = _as(ui, services, "reader", Grant(accounts=[account_id], allow=["mail.read"]))
    page = ui.get(f"/ui/users/{me}?tab=settings").text
    assert "Time zone" in page
    assert not any(card in page for card in cards)
    me = _as(ui, services, "agent", Grant(accounts=[account_id], allow=["drafts"]))
    page = ui.get(f"/ui/users/{me}?tab=settings").text
    assert all(card in page for card in cards)


def test_a_reader_still_sees_the_addresses_it_keeps(
    ui: TestClient, services: Services, account_id: str
) -> None:
    me = _as(ui, services, "reader", Grant(accounts=[account_id], allow=["mail.read"]))
    user = services.repositories.users.get(me)
    services.repositories.users.save(
        user.model_copy(update={"attach_urls": ["https://files.example.org/"]})
    )
    page = ui.get(f"/ui/users/{me}?tab=settings").text
    assert "Addresses to fetch files from" in page
    assert '<span class="mono">https://files.example.org/</span>' in page
