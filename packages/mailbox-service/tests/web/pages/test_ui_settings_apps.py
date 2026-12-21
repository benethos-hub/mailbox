"""The app of each provider on the page Settings: a dialog per provider
that changes it as a whole with the password once more, says how many
accounts a change asks to connect again, never shows a secret, and
removes the app or takes it from the settings file."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Account, ProviderType

from ...conftest import CHEAP, browser_admin
from ...ui_helpers import post, sign_in

# What stands in for client secrets here, never on the page.
NEVER_SHOWN = "never-shown-on-the-page"
NEW_ONE = "another-one-never-shown"

# The vault needs a key to seal.
pytestmark = pytest.mark.usefixtures("master_key")


@pytest.fixture
def google_set() -> Iterator[tuple[TestClient, Services, str]]:
    """A service whose settings file names a Google client, taken into the
    database at a start with keys, and its admin signed in."""
    settings = Settings(
        storage="memory",
        oauth_google_client_id="client.example.org",
        oauth_google_client_secret=SecretStr(NEVER_SHOWN),
    )
    services = build_services(settings, password_hasher=CHEAP)
    services.vault.initialize()
    services.settings.live.take_once()
    services.repositories.accounts.add(
        Account(id="acc_gmail", provider=ProviderType.GMAIL, email="a@example.org")
    )
    with TestClient(create_app(settings, services)) as client:
        name, password = browser_admin(services)
        sign_in(client, name, password)
        yield client, services, password


def _secret(services: Services) -> str | None:
    value = services.settings.live.current().oauth_google_client_secret
    return None if value is None else value.get_secret_value()


def test_each_app_has_a_dialog_that_never_shows_a_secret(
    google_set: tuple[TestClient, Services, str],
) -> None:
    client, _, _ = google_set
    page = client.get("/ui/settings").text
    assert 'id="app-google"' in page and 'id="app-microsoft"' in page
    assert "1 connected Gmail account, of every user," in page
    assert "0 connected Microsoft accounts" not in page
    assert "No Microsoft account is connected now" in page
    secret = page.split('id="f-app-google-secret"', 1)[1].split(">", 1)[0]
    assert "value=" not in secret and 'type="password"' in secret
    assert "Empty keeps the secret set now" in page
    assert NEVER_SHOWN not in page
    # The project's app of Microsoft is not removed: nothing is set.
    assert 'id="remove-app-google"' in page
    assert 'id="remove-app-microsoft"' not in page


def test_a_new_secret_for_the_same_client_asks_for_the_password(
    google_set: tuple[TestClient, Services, str],
) -> None:
    client, services, password = google_set
    form = {"client_id": "client.example.org", "secret": NEW_ONE}
    post(client, "/ui/settings/app/google", form)
    assert _secret(services) == NEVER_SHOWN
    answer = post(client, "/ui/settings/app/google", {**form, "password": password})
    assert "App changed." in answer.text
    assert _secret(services) == NEW_ONE
    assert NEW_ONE not in answer.text and NEVER_SHOWN not in answer.text


def test_a_new_client_id_without_its_secret_is_refused(
    google_set: tuple[TestClient, Services, str],
) -> None:
    client, services, password = google_set
    form = {"client_id": "other.example.org", "password": password}
    answer = post(client, "/ui/settings/app/google", form)
    assert "both its id" in answer.text
    assert 'id="app-google" aria-labelledby' in answer.text
    assert "data-open" in answer.text.split('id="app-google"', 1)[1].split(">", 1)[0]
    assert services.settings.live.current().oauth_google_client_id == (
        "client.example.org"
    )


def test_the_app_of_microsoft_with_its_tenant(
    google_set: tuple[TestClient, Services, str],
) -> None:
    client, services, password = google_set
    form = {
        "client_id": "app-1",
        "secret": NEW_ONE,
        "tenant": "organizations",
        "password": password,
    }
    post(client, "/ui/settings/app/microsoft", form)
    current = services.settings.live.current()
    assert (current.oauth_microsoft_client_id, current.oauth_microsoft_tenant) == (
        "app-1",
        "organizations",
    )
    assert 'id="remove-app-microsoft"' in client.get("/ui/settings").text


def test_an_app_removed_and_taken_from_the_settings_file_again(
    google_set: tuple[TestClient, Services, str],
) -> None:
    client, services, password = google_set
    assert (
        "Without a client, Gmail connects over IMAP" in client.get("/ui/settings").text
    )
    answer = post(client, "/ui/settings/app/google/remove", {"password": password})
    assert "App removed." in answer.text
    assert services.settings.live.current().oauth_google_client_id is None
    assert 'id="take-app-google"' in answer.text
    answer = post(client, "/ui/settings/app/google/take", {"password": password})
    assert "The secret is still held by MAILBOX_SERVICE_OAUTH_GOOGLE_CLIENT_SECRET" in (
        answer.text
    )
    assert _secret(services) == NEVER_SHOWN
    assert NEVER_SHOWN not in answer.text


def test_an_app_not_changed_here_is_refused(
    google_set: tuple[TestClient, Services, str],
) -> None:
    client, _, password = google_set
    answer = post(client, "/ui/settings/app/yahoo", {"password": password})
    assert "The app yahoo is not changed here." in answer.text


def _block(page: str, title: str) -> str:
    """The block of the app ``title``: its facts and its steps."""
    return page.split(f"<dt>{title}</dt>", 1)[1].split("</div>\n  </dd>", 1)[0]


def test_each_app_is_a_block_with_its_facts_and_its_steps(
    google_set: tuple[TestClient, Services, str],
) -> None:
    client, _, _ = google_set
    page = client.get("/ui/settings").text
    assert "<dt>Apps</dt>" not in page and "Microsoft: client id" not in page
    microsoft = _block(page, "Microsoft app")
    google = _block(page, "Google client")
    assert "<dt>Who may sign in</dt>" in microsoft
    assert 'data-dialog="app-microsoft"' in microsoft
    assert 'data-dialog="app-google"' not in microsoft
    assert 'data-dialog="app-google"' in google
    assert 'data-dialog="remove-app-google"' in google
    # An empty client id says what signs in instead of a dash.
    client_id = microsoft.split("<dt>Client id</dt>", 1)[1].split("</dd>", 1)[0]
    assert client_id.split("<dd>", 1)[1].split()[:3] == ["the", "project&#39;s", "app"]
    shown = google.split("<dt>Client id</dt><dd>", 1)[1].split()[0]
    assert shown == "client.example.org"


def test_an_empty_google_client_reads_none() -> None:
    settings = Settings(storage="memory")
    services = build_services(settings, password_hasher=CHEAP)
    services.vault.initialize()
    services.settings.live.take_once()
    with TestClient(create_app(settings, services)) as client:
        sign_in(client, *browser_admin(services))
        page = client.get("/ui/settings").text
    google = _block(page, "Google client")
    client_id = google.split("<dt>Client id</dt>", 1)[1].split("</dd>", 1)[0]
    assert client_id.split("<dd>", 1)[1].split()[0] == "none"
    assert "No Gmail account is connected now" in page
