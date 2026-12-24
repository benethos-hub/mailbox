"""The small words of the UI: one name for one thing (UI 4.7)."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.data.secrets import totp

from ...conftest import ADMIN, UI_PASSWORD, browser_admin, browser_user
from ...ui_helpers import post, sign_in, try_sign_in

pytestmark = pytest.mark.usefixtures("master_key")
READER = Grant(accounts=["*"], allow=["mail.read"])


def _one_device(services: Services, name: str) -> str:
    """A phone as the one device of the user of this name: its secret's
    next code, to sign in with."""
    user = services.auth.user_named(name)
    assert user is not None
    access = services.auth.access_of(user.id)
    assert access is not None
    begun = asyncio.run(services.totp.begin(access, "Phone", UI_PASSWORD))
    step = totp.step_of(datetime.now(UTC))
    services.totp.confirm(
        access, begun.name, begun.secret, totp.code(begun.secret, step)
    )
    return totp.code(begun.secret, step + 1)


@pytest.fixture
def admin(app_client: TestClient, services: Services) -> TestClient:
    """A second browser, signed in as a user with every right."""
    browser = TestClient(app_client.app)
    sign_in(browser, *browser_admin(services))
    return browser


def test_device_passkey_and_second_factor_each_have_one_meaning(
    app_client: TestClient, admin: TestClient, services: Services
) -> None:
    services.vault.initialize()
    name, password = browser_user(services, service=["admin"])
    code = _one_device(services, name)
    try_sign_in(app_client, name, password)
    page = app_client.get("/ui/login/code")
    nonce = re.search(r'name="nonce" value="([^"]+)"', page.text)
    assert nonce is not None
    app_client.post("/ui/login/code", data={"code": code, "nonce": nonce[1]})
    own = app_client.get("/ui/second-factor").text
    assert "It is the last one: the second factor is off then" in own
    assert "It is the last device" not in own
    user = services.auth.user_named(name)
    assert user is not None
    other = admin.get(f"/ui/users/{user.id}?tab=access").text
    assert "<th>Name</th><th>Method</th>" in other
    assert ">Remove the second factor<" in other.replace("</svg> ", "</svg>")
    assert "Remove every device" not in other


def _cells(page: str, name: str) -> list[str]:
    """The cells of the row that starts with ``name``, as text."""
    row = page.split(f'<td class="name">{name}</td>', 1)[1].split("</tr>", 1)[0]
    return [re.sub(r"<[^>]+>", "", cell).strip() for cell in row.split("<td")[1:]]


def test_what_was_never_used_says_not_yet(
    app_client: TestClient, admin: TestClient, services: Services
) -> None:
    services.vault.initialize()
    name, password = browser_user(services, service=["admin"])
    user = services.auth.user_named(name)
    assert user is not None
    before = admin.get(f"/ui/users/{user.id}?tab=access").text
    assert "<dt>Last sign-in</dt><dd>not yet</dd>" in before
    sign_in(app_client, name, password)
    _one_device(services, name)
    other = admin.get(f"/ui/users/{user.id}?tab=access").text
    assert "<dt>Last sign-in</dt><dd>not yet</dd>" not in other
    assert _cells(other, "Phone")[2] == ">not yet"


def test_the_users_list_names_own_rights_and_rights_by_roles(
    admin: TestClient, services: Services
) -> None:
    services.roles.create_role(ADMIN, "readers", [READER])
    services.users.create_user(ADMIN, "guest", ["readers"], [])
    page = admin.get("/ui/users").text
    assert "<th>Own rights</th>" in page and "<th>Rights</th>" not in page
    row = re.search(r'href="/ui/users/usr_[^"]+">guest</a>.*?</tr>', page, re.S)
    assert row is not None
    assert '<span class="muted">by its roles</span>' in row[0]


def test_a_token_says_never_not_yet_and_where_it_goes(
    admin: TestClient, services: Services
) -> None:
    user = services.users.create_user(ADMIN, "bot", [], [READER])
    page = post(admin, f"/ui/users/{user.id}/tokens", {"name": "laptop"}).text
    assert "as a Bearer token" in page and "<code>MAILBOX_SERVICE_TOKEN</code>" in page
    row = re.search(r'<td class="name">laptop<.*?</tr>', page, re.S)
    assert row is not None
    assert "<td>never</td>" in row[0] and "<td>not yet</td>" in row[0]
    assert '<label for="f-token-name">Name</label>' in page


def test_service_rights_have_one_name_wherever_a_label_stands(
    admin: TestClient, services: Services
) -> None:
    user = services.users.create_user(ADMIN, "keeper", [], [], service=["users.read"])
    listed = admin.get("/ui/users").text
    assert '<span class="muted">Service rights</span>' in listed
    page = admin.get(f"/ui/users/{user.id}").text
    assert "<dt>Service rights</dt>" in page and "Of the service" not in page
    form = admin.get("/ui/users/new").text
    assert '<span class="label" id="l-service-groups">Groups</span>' in form
    assert ">Single rights</label>" in form and "Rights of the service" not in form


def test_the_service_card_says_no_account_and_links_the_setting(
    admin: TestClient, services: Services
) -> None:
    card = admin.get("/ui").text
    assert "No account is connected yet." in card and "All is well" not in card
    link = '<a href="/ui/settings?open=sync#group-sync">Seconds between two polls</a>'
    assert link in card and "MAILBOX_SERVICE_SYNC_INTERVAL" not in card
    assert "<dt>Webhooks of all users</dt><dd>none</dd>" in card


def test_the_service_card_names_the_setting_without_a_link_where_one_may_not(
    app_client: TestClient, services: Services
) -> None:
    status = Grant(accounts=["*"], allow=["accounts.read"])
    sign_in(app_client, *browser_user(services, status))
    card = app_client.get("/ui").text
    assert "</span> Seconds between two polls is 0." in card
    assert "/ui/settings?open=sync" not in card


def test_the_recovery_key_says_it_can_be_shown_again(
    admin: TestClient, services: Services
) -> None:
    services.vault.initialize()
    asked = admin.get("/ui/recovery-key").text
    assert "The service log and the audit note that it was shown" in asked
    shown = post(admin, "/ui/recovery-key", {"password": UI_PASSWORD}).text
    assert '<span class="tag warn">gone when you leave this page</span>' in shown
    assert "You can show it again here, with your password." in shown
    assert "shown this once" not in shown
