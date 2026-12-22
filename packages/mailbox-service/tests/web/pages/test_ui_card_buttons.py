"""A form that belongs to a card ends in it: the buttons are the card's
last row (docs/mailbox-service/ui/pages.md 4.3). The password, on the
page Password and on the tab Settings of one's own page, and the time
zone keep their buttons inside their card."""

from __future__ import annotations

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import ADMIN

OPENER = '<button class="primary" type="button" data-dialog="change-password">'
SAVE = '<button class="primary" type="submit">'


def _card(page: str, title: str) -> str:
    """The card of a title, from its section to the end of that section."""
    head = page.index(f"<h2>{title}</h2>")
    start = page.rindex('<section class="card', 0, head)
    return page[start : page.index("</section>", head)]


def _own_settings(ui: TestClient, services: Services) -> str:
    me = next(u for u in services.users.list_users(ADMIN) if u.name == "admin")
    return ui.get(f"/ui/users/{me.id}?tab=settings").text


def test_change_password_ends_its_card_on_the_page_password(ui: TestClient) -> None:
    page = ui.get("/ui/password").text
    card = _card(page, "Change your password")
    assert OPENER in card
    assert card.rindex('<div class="form-actions">') > card.index('id="f-repeat"')
    # The dialog stays in the form, outside the card, and sends it.
    assert 'id="change-password"' not in card
    assert page.index('id="change-password"') < page.index("</form>", page.index(card))


def test_change_password_ends_its_card_on_the_tab_settings(
    ui: TestClient, services: Services
) -> None:
    card = _card(_own_settings(ui, services), "Change your password")
    assert OPENER in card


def test_the_save_of_the_time_zone_ends_its_card(
    ui: TestClient, services: Services
) -> None:
    card = _card(_own_settings(ui, services), "Time zone")
    assert SAVE in card
    assert card.index(SAVE) > card.index('id="f-zone"')
