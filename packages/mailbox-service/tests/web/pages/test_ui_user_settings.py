"""The tab Settings of a user's page: on the own page, which every user
opens, the password, the time zone and the addresses, which left the
account menu. On another's page the zone is read and not chosen."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, create_app
from benethos_mailbox_service.config import Settings

from ...conftest import ADMIN, UI_PASSWORD, browser_user
from ...ui_helpers import post, sign_in


def _reader(services: Services) -> tuple[TestClient, str]:
    """A user without users.read, signed in, and its id."""
    client = TestClient(create_app(Settings(storage="memory"), services))
    name, password = browser_user(services, service=["metrics"])
    sign_in(client, name, password)
    [user] = [u for u in services.users.list_users(ADMIN) if u.name == name]
    return client, user.id


def test_every_user_opens_its_own_page_and_its_settings(services: Services) -> None:
    client, user_id = _reader(services)
    other = services.users.create_user(ADMIN, "other", [], [])
    home = client.get("/ui").text
    assert f'<a class="item" href="/ui/users/{user_id}">' in home
    page = client.get(f"/ui/users/{user_id}?tab=settings")
    assert page.status_code == 200
    text = page.text
    assert 'aria-current="page">' in text and "Settings</a>" in text
    # The own password, with the way back to this tab.
    assert (
        '<form method="post" action="/ui/password" data-proof="change-password">'
        in text
    )
    assert '<input type="hidden" name="back" value="settings" />' in text
    # The zone to choose, the second factor linked. No addresses to fetch
    # files from: the user may neither draft nor send and keeps none.
    assert '<form method="post" action="/ui/time-zone">' in text
    assert '<input id="f-zone" name="zone" list="zone-names"' in text
    assert "Addresses to fetch files from" not in text
    assert '<a href="/ui/second-factor">Set up a second factor</a>' in text
    # No way to a list it cannot open, and another user stays closed.
    assert 'href="/ui/users"' not in text.split("<main")[1]
    assert client.get(f"/ui/users/{other.id}").status_code == 403


def test_the_menu_marks_the_own_page_when_it_is_shown(services: Services) -> None:
    client, user_id = _reader(services)
    own = client.get(f"/ui/users/{user_id}").text
    assert (
        f'<a class="item active" href="/ui/users/{user_id}" aria-current="page">' in own
    )
    factor = client.get("/ui/second-factor").text
    assert '<a class="item active" href="/ui/second-factor" aria-current="page">' in (
        factor
    )
    assert f'<a class="item" href="/ui/users/{user_id}">' in factor


def test_the_password_and_the_zone_return_to_the_tab(services: Services) -> None:
    client, user_id = _reader(services)
    tab = f"/ui/users/{user_id}?tab=settings"
    refused = post(
        client,
        "/ui/password",
        {
            "back": "settings",
            "current_password": "not the one",
            "new_password": "a few words in a row",
            "repeat_password": "a few words in a row",
        },
    )
    assert str(refused.url).endswith(tab)
    assert re.search(r'<dialog [^>]*id="change-password"[^>]* data-open', refused.text)
    assert "Your password is not right." in refused.text
    fresh = "a few words in a row"
    changed = post(
        client,
        "/ui/password",
        {
            "back": "settings",
            "current_password": UI_PASSWORD,
            "new_password": fresh,
            "repeat_password": fresh,
        },
    )
    assert str(changed.url).endswith(tab) and "Password changed." in changed.text
    zoned = post(client, "/ui/time-zone", {"zone": "Europe/Berlin"})
    assert str(zoned.url).endswith(tab)
    assert "Times are now in Europe/Berlin." in zoned.text
    assert 'list="zone-names" value="Europe/Berlin"' in zoned.text


def test_on_anothers_page_the_zone_is_read_only(
    ui: TestClient, services: Services
) -> None:
    anna = services.users.create_user(ADMIN, "anna", [], [], ui_sign_in=True)
    services.repositories.users.set_zone(anna.id, "Asia/Tokyo")
    page = ui.get(f"/ui/users/{anna.id}?tab=settings").text
    assert "<dt>Shows times in</dt><dd>Asia/Tokyo</dd>" in page
    assert 'name="zone"' not in page and 'action="/ui/password"' not in page
    assert f'action="/ui/users/{anna.id}/attach-urls"' in page


def test_the_sign_in_is_changed_as_it_is_chosen_on_new_user(
    ui: TestClient, services: Services
) -> None:
    bot = services.users.create_user(ADMIN, "bot", [], [])
    access = ui.get(f"/ui/users/{bot.id}?tab=access").text
    assert (
        f'off: an API user, tokens only · <a href="/ui/users/{bot.id}'
        '?tab=rights#sign-in">Change</a>'
    ) in access
    rights = ui.get(f"/ui/users/{bot.id}").text
    field = rights.split('<div class="field" id="sign-in">')[1].split("</div>")[0]
    assert '<span class="label">Sign-in</span>' in field
    assert 'name="signs_in_to" value="api" checked />' in field
    assert 'name="signs_in_to" value="ui" />' in field
    assert 'name="disabled" value="1"' in field
    post(ui, f"/ui/users/{bot.id}", {"name": "bot", "signs_in_to": "ui"})
    assert services.users.get_user(ADMIN, bot.id).ui_sign_in
    # Without the choice in the form the sign-in stays as it is.
    post(ui, f"/ui/users/{bot.id}", {"name": "bot"})
    assert services.users.get_user(ADMIN, bot.id).ui_sign_in


def test_a_new_api_user_lands_where_its_token_is_made(
    ui: TestClient, services: Services
) -> None:
    made = post(ui, "/ui/users", {"name": "desktop", "signs_in_to": "api"})
    user = services.auth.user_named("desktop")
    assert user is not None
    assert str(made.url).endswith(f"/ui/users/{user.id}?tab=access")
    assert "desktop created. It has no token yet: make one below." in made.text
    assert 'id="f-token-name"' in made.text
    # A user of the UI gets its one-time password on Rights, as before.
    person = post(ui, "/ui/users", {"name": "person", "signs_in_to": "ui"})
    assert "person created." in person.text and "no token yet" not in person.text


def test_an_address_that_only_takes_a_form_is_no_page(
    ui: TestClient, app_client: TestClient
) -> None:
    unknown = ui.get("/ui/no-such-page")
    assert unknown.status_code == 404
    for path in ("/ui/time-zone", "/ui/attach-urls"):
        for client in (ui, app_client):
            answer = client.get(path, follow_redirects=False)
            assert answer.status_code == 404, path
            assert "<title>" in answer.text
        assert ui.get(path).text == unknown.text.replace("/ui/no-such-page", path)


def test_settings_is_the_first_tab_and_opens_the_own_page(
    ui: TestClient, services: Services
) -> None:
    """Settings leads the tabs. The own page opens on it, another's on
    Rights, and a form of Rights comes back to Rights."""
    [me] = [u for u in services.users.list_users(ADMIN) if u.name == "admin"]
    other = services.users.create_user(ADMIN, "other", [], [])
    own = ui.get(f"/ui/users/{me.id}").text
    tabs = own[own.index('<nav class="tabs"') :]
    tabs = tabs[: tabs.index("</nav>")]
    assert [tabs.index(f"?tab={key}") for key in ("settings", "rights", "access")] == (
        sorted(tabs.index(f"?tab={key}") for key in ("settings", "rights", "access"))
    )
    active = 'class="active" aria-current="page"'
    assert f'?tab=settings" {active}' in own
    another = ui.get(f"/ui/users/{other.id}").text
    assert f'?tab=rights" {active}' in another
    saved = post(ui, f"/ui/users/{other.id}", {"name": "other"}, follow_redirects=False)
    assert saved.headers["location"] == f"/ui/users/{other.id}?tab=rights"
