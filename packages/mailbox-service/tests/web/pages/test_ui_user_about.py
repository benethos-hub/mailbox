"""The name and the description of a user, at the top of the tab
Settings: a card that saves both, for whoever may change the user, and
the facts for anyone else, the user itself without the right among
them. The name left the form Change of the tab Rights."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings

from ...conftest import ADMIN, browser_user
from ...ui_helpers import post, sign_in

TEXT = "Reads the mail of the night shift"


def _card(page: str) -> str:
    """The form of the card Name and description."""
    found = re.search(
        r'<form method="post" action="/ui/users/[^"]+/about".*?</form>', page, re.S
    )
    assert found, "no card of name and description"
    return found[0]


def test_the_card_stands_first_on_the_tab_and_holds_its_save(
    ui: TestClient, services: Services
) -> None:
    night = services.users.create_user(ADMIN, "night", [], [], description=TEXT)
    page = ui.get(f"/ui/users/{night.id}?tab=settings").text
    card = _card(page)
    assert "<h2>Name and description</h2>" in card
    assert 'id="f-about-name" name="name" value="night" required' in card
    assert f'name="description" value="{TEXT}" maxlength="200"' in card
    assert "Optional. What this user is or is for." in card
    # Save is the last row of the card, inside its section.
    section = card[card.index('<section class="card">') : card.index("</section>")]
    assert re.search(r'<button class="primary" type="submit">.*Save</button>', section)
    # The first card of the tab.
    assert page.index("Name and description") < page.index("<h2>Time zone</h2>")
    # The name is not changed in the form of the rights.
    rights = ui.get(f"/ui/users/{night.id}?tab=rights").text
    assert 'name="name"' not in rights


def test_a_save_changes_both_and_an_empty_description_takes_it_away(
    ui: TestClient, services: Services
) -> None:
    night = services.users.create_user(ADMIN, "night", [], [])
    url = f"/ui/users/{night.id}/about"
    saved = post(ui, url, {"name": " nights ", "description": f" {TEXT} "})
    assert str(saved.url).endswith(f"/ui/users/{night.id}?tab=settings")
    assert "Saved." in saved.text
    stored = services.users.get_user(ADMIN, night.id)
    assert (stored.name, stored.description) == ("nights", TEXT)
    post(ui, url, {"name": "nights", "description": ""})
    assert services.users.get_user(ADMIN, night.id).description is None


def test_a_refusal_marks_its_field_and_keeps_what_was_typed(
    ui: TestClient, services: Services
) -> None:
    night = services.users.create_user(ADMIN, "night", [], [], description=TEXT)
    services.users.create_user(ADMIN, "day", [], [])
    url = f"/ui/users/{night.id}/about"
    long = "x" * 201
    refused = post(ui, url, {"name": "renamed", "description": long})
    assert refused.status_code == 400
    card = _card(refused.text)
    assert f'value="{long}"' in card and 'value="renamed"' in card
    assert 'aria-describedby="e-description h-about-description"' in card
    assert "200 characters at most" in card
    taken = post(ui, url, {"name": "day", "description": "kept"})
    assert taken.status_code == 400
    card = _card(taken.text)
    assert 'aria-describedby="e-name"' in card and 'value="kept"' in card
    stored = services.users.get_user(ADMIN, night.id)
    assert (stored.name, stored.description) == ("night", TEXT)


def test_without_the_right_both_are_facts(services: Services) -> None:
    client = TestClient(create_app(Settings(storage="memory"), services))
    name, password = browser_user(services, service=["users.read"])
    sign_in(client, name, password)
    [me] = services.users.list_users(ADMIN, name=name)
    services.users.update_user(ADMIN, me.id, description=TEXT)
    other = services.users.create_user(ADMIN, "other", [], [])
    for user_id, shown in ((me.id, TEXT), (other.id, "none")):
        page = client.get(f"/ui/users/{user_id}?tab=settings").text
        assert "/about" not in page
        assert "<h2>Name and description</h2>" in page
        assert f"<dt>Description</dt><dd>{shown}</dd>" in page
    refused = post(
        client, f"/ui/users/{me.id}/about", {"name": "me", "description": ""}
    )
    assert refused.status_code in (400, 403)
    assert services.users.get_user(ADMIN, me.id).description == TEXT


def test_new_user_takes_a_description_and_keeps_it_after_a_refusal(
    ui: TestClient, services: Services
) -> None:
    page = ui.get("/ui/users/new").text
    assert 'id="f-description" name="description" value="" maxlength="200"' in page
    assert "Optional. What this user is or is for." in page
    refused = post(ui, "/ui/users", {"name": "night", "description": "a\x07b"})
    assert refused.status_code == 400
    assert 'aria-describedby="e-description h-description"' in refused.text
    assert 'value="night"' in refused.text
    kept = post(
        ui,
        "/ui/users",
        {
            "name": "night",
            "description": TEXT,
            "grants": "1",
            "g0_accounts": "*",
            "g0_allow": "mail.read",
            "g0_max": "x",
        },
    )
    assert kept.status_code == 400 and f'value="{TEXT}"' in kept.text
    made = post(ui, "/ui/users", {"name": "night", "description": f" {TEXT} "})
    assert "night created." in made.text
    [night] = services.users.list_users(ADMIN, name="night")
    assert night.description == TEXT


LONG = "A reader for the team that answers the mail of the night shift, and more"


def test_the_description_stands_under_the_name_cut_where_it_is_long(
    ui: TestClient, services: Services
) -> None:
    services.users.create_user(ADMIN, "night", [], [], description=TEXT)
    long = services.users.create_user(ADMIN, "team", [], [], description=LONG)
    services.users.create_user(ADMIN, "plain", [], [])
    rows = ui.get("/ui/users").text
    # Short: whole and without a tooltip.
    assert f'<span class="sub">{TEXT}</span>' in rows
    # Long: cut at 60 with the ellipsis, the whole as its tooltip.
    cut = LONG[:59] + "…"
    assert f'<span class="sub" title="{LONG}">{cut}</span>' in rows
    assert len(cut) == 60
    # None: no line at all for that user.
    plain = rows[rows.index(">plain</a>") :]
    assert not plain[: plain.index("</td>")].count('class="sub"')
    # Whole in the head of the user's page.
    head = ui.get(f"/ui/users/{long.id}").text
    assert f'<div class="sub">{LONG}</div>' in head


def test_the_overview_and_a_role_show_it(ui: TestClient, services: Services) -> None:
    me = next(u for u in services.users.list_users(ADMIN) if u.name == "admin")
    services.users.update_user(ADMIN, me.id, description=TEXT)
    home = ui.get("/ui").text
    assert f'<dd>admin<span class="sub">{TEXT}</span></dd>' in home
    services.roles.create_role(ADMIN, "night-role", [])
    services.users.update_user(ADMIN, me.id, roles=["night-role"])
    role = ui.get("/ui/roles/night-role").text
    assert f'href="/ui/users/{me.id}" title="{TEXT}">admin</a>' in role


def test_the_search_of_users_says_it_finds_in_the_description(
    ui: TestClient, services: Services
) -> None:
    services.users.create_user(ADMIN, "night", [], [], description=TEXT)
    services.users.create_user(ADMIN, "day", [], [])
    page = ui.get("/ui/users", params={"name": "night shift"}).text
    assert 'placeholder="Name or description" aria-label="Name or description"' in page
    assert ">night</a>" in page and ">day</a>" not in page


def test_the_card_of_the_rights_says_what_it_holds(
    ui: TestClient, services: Services
) -> None:
    bot = services.users.create_user(ADMIN, "bot", [], [])
    other = ui.get(f"/ui/users/{bot.id}?tab=rights").text
    assert "<h2>Change rights and sign-in</h2>" in other
    me = next(u for u in services.users.list_users(ADMIN) if u.name == "admin")
    own = ui.get(f"/ui/users/{me.id}?tab=rights").text
    assert "<h2>Change rights</h2>" in own and "sign-in</h2>" not in own
    services.roles.create_role(ADMIN, "night-role", [])
    role = ui.get("/ui/roles/night-role").text
    assert "<h2>Change rights</h2>" in role
    for page in (other, own, role):
        assert "<h2>Change</h2>" not in page
