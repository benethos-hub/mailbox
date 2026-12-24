"""The account pages of the configuration UI."""

from __future__ import annotations

import html
import re
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import FormData

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import (
    Account,
    Candidate,
    Discovery,
    Grant,
    Hint,
    ProviderType,
)
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.errors import NotSupportedError, ProviderAuthError

from ...conftest import ADMIN, browser_user
from ...ui_helpers import post, sign_in


class FoundBy:
    """Discovery without the network: always the same answer, a server
    for a password and a sign-in this deployment has no app for, both
    named by ``source``."""

    def __init__(self, source: str = "mx") -> None:
        self.asked: list[str] = []
        self.source = source

    async def discover(self, caller: Any, email: str) -> Discovery:
        caller.require("discover_account")
        self.asked.append(email)
        return Discovery(
            email=email,
            domain=email.rpartition("@")[2],
            candidates=[
                Candidate(
                    provider=ProviderType.IMAP,
                    name="Example Mail",
                    credential="app_password",
                    source=self.source,
                    confirmed=False,
                    settings={"host": "imap.example.org", "port": 993},
                ),
                Candidate(
                    provider=ProviderType.GMAIL,
                    credential="oauth",
                    source=self.source,
                    confirmed=True,
                ),
            ],
            hints=[Hint(text="Turn on IMAP in the provider's settings first.")],
        )


def test_the_list(ui: TestClient, account_id: str) -> None:
    page = ui.get("/ui/accounts").text
    assert "me@example.com" in page
    assert f'href="/ui/accounts/{account_id}"' in page
    assert "connected" in page
    assert "Connect an account" in page


def test_discovery_offers_what_can_be_connected(ui: TestClient) -> None:
    found = FoundBy()
    ui.app.state.services = replace(ui.app.state.services, discovery=found)  # type: ignore[attr-defined]
    page = post(ui, "/ui/accounts/discover", {"email": "new@example.org"})
    assert found.asked == ["new@example.org"]
    assert page.status_code == 200
    assert "Example Mail" in page.text
    assert 'value="imap.example.org"' in page.text
    assert "check these servers" in page.text  # not from a trusted source
    assert "App password" in page.text
    assert "Turn on IMAP" in page.text
    ways = page.text.split("What the sources answered")[0]
    # No app for Gmail here. The project's app for Microsoft is offered,
    # since a custom domain can be at Microsoft.
    assert "/ui/oauth/gmail" not in ways
    assert "Sign in with your provider" in ways
    assert 'action="/ui/oauth/microsoft/device"' in ways


def test_cancel_stands_beside_connect(ui: TestClient) -> None:
    cancel = '<a class="btn" href="/ui/accounts">Cancel</a>'
    # Before the lookup there is no Connect: Cancel ends the page.
    first = ui.get("/ui/accounts/new").text
    assert f'<div class="form-actions">{cancel}</div>' in first
    ui.app.state.services = replace(ui.app.state.services, discovery=FoundBy())  # type: ignore[attr-defined]
    page = post(ui, "/ui/accounts/discover", {"email": "new@example.org"}).text
    assert f"Connect</button>{cancel}</div>" in page
    assert f'<div class="form-actions">{cancel}</div>' not in page


def test_a_found_way_puts_the_other_ways_behind_one_line(ui: TestClient) -> None:
    ui.app.state.services = replace(ui.app.state.services, discovery=FoundBy())  # type: ignore[attr-defined]
    page = post(ui, "/ui/accounts/discover", {"email": "new@example.org"}).text
    # The way found, then one closed fold with everything else in it.
    order = [
        "<h2>Example Mail</h2>",
        '<details class="more-ways">',
        "<h2>Other ways to connect</h2>",
        "<h2>Sign in with your provider</h2>",
        "<h2>Set up IMAP by hand</h2>",
        "<h2>Set up POP3 by hand</h2>",
        "<h2>Set up JMAP by hand</h2>",
        "<h2>What the sources answered</h2>",
    ]
    at = [page.index(text) for text in order]
    assert at == sorted(at)
    # The line and everything behind it stand closed.
    assert " open>" not in page[at[1] :]


def test_a_preset_offers_no_sign_in_with_another_provider(ui: TestClient) -> None:
    """The domain is the provider's own: the address is not at Microsoft."""
    ui.app.state.services = replace(  # type: ignore[attr-defined]
        ui.app.state.services, discovery=FoundBy("preset")
    )
    page = post(ui, "/ui/accounts/discover", {"email": "new@example.org"}).text
    assert "<h2>Example Mail</h2>" in page
    assert "<h2>Other ways to connect</h2>" in page
    assert "<h2>Set up IMAP by hand</h2>" in page
    assert "Sign in with your provider" not in page
    assert "/ui/oauth/" not in page


def test_connect_an_account(ui: TestClient, services: Services) -> None:
    created = post(
        ui,
        "/ui/accounts",
        {
            "email": "added@example.org",
            "display_name": "Added",
            "provider": "memory",
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    location = created.headers["location"]
    assert location.startswith("/ui/accounts/acc_")
    page = ui.get(location).text
    assert "added@example.org connected." in page
    [account] = [
        services.adapters.record(i)
        for i in services.adapters.ids()
        if services.adapters.record(i).email == "added@example.org"
    ]
    assert account.display_name == "Added"


def test_an_unknown_provider_is_refused(ui: TestClient) -> None:
    answer = post(
        ui, "/ui/accounts", {"email": "x@example.org", "provider": "carrier-pigeon"}
    )
    assert "Unknown provider." in answer.text
    # The forms always send one: none is no IMAP account by default.
    answer = post(ui, "/ui/accounts", {"email": "x@example.org"})
    assert "Unknown provider." in answer.text


@pytest.mark.usefixtures("master_key")
@pytest.mark.parametrize("port", ["\u00b2", "9" * 5000])
def test_a_port_in_odd_digits_is_refused_by_the_form(
    ui: TestClient, services: Services, port: str
) -> None:
    services.vault.initialize()
    answer = post(
        ui,
        "/ui/accounts",
        {
            "email": "odd@example.org",
            "provider": "imap",
            "host": "imap.example.org",
            "port": port,
            "password": "pw",
        },
    )
    assert answer.status_code == 400
    assert 'value="odd@example.org"' in answer.text


def test_change_verify_and_remove(ui: TestClient, account_id: str) -> None:
    url = f"/ui/accounts/{account_id}"
    page = ui.get(url).text
    assert account_id in page and "Remove account" in page
    assert '<a href="/ui/accounts">Accounts</a>' in page  # the breadcrumb
    # Facts first, then Change, then the danger card last.
    assert page.index("<h2>Account</h2>") < page.index("<h2>Change</h2>")
    assert page.index("<h2>Change</h2>") < page.index("Remove account")
    saved = post(ui, url, {"display_name": "Renamed"})
    assert "Saved." in saved.text and "Renamed" in saved.text
    verified = post(ui, f"{url}/verify")
    assert "Status: connected." in verified.text
    removed = post(ui, f"{url}/delete")
    assert "Account removed" in removed.text
    assert "me@example.com" not in removed.text
    assert ui.get(url).status_code == 404


def test_a_message_is_shown_once_and_never_taken_from_a_link(
    ui: TestClient, account_id: str
) -> None:
    url = f"/ui/accounts/{account_id}"
    saved = post(ui, url, {"display_name": "Renamed"})
    assert "Saved." in saved.text
    assert "Saved." not in str(saved.url)
    assert "Saved." not in ui.get(url).text
    forged = ui.get(f"{url}?err=Call+this+number&msg=Call+this+number").text
    assert "Call this number" not in forged


def test_a_reader_sees_no_forms(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    sign_in(
        app_client,
        *browser_user(
            services, Grant(accounts=[account_id], allow=["accounts.read", "mail.read"])
        ),
    )
    page = app_client.get(f"/ui/accounts/{account_id}").text
    assert "me@example.com" in page
    assert "Remove account" not in page and "New password" not in page
    assert "Connect an account" not in app_client.get("/ui/accounts").text
    assert app_client.get("/ui/accounts/new").status_code == 403
    refused = post(app_client, f"/ui/accounts/{account_id}/delete")
    assert "You may not do this. It needs the right to" in refused.text


def test_an_unknown_account_is_404(ui: TestClient) -> None:
    assert ui.get("/ui/accounts/acc_nothing").status_code == 404


def test_a_failed_connect_never_echoes_the_password(ui: TestClient) -> None:
    """Here the keys do not exist yet, so storing fails."""
    answer = post(
        ui,
        "/ui/accounts",
        {
            "email": "x@example.org",
            "provider": "memory",
            "password": "secret-pw",
            "display_name": "Kept",
            "host": "imap.example.org",
        },
    )
    # The page again, the reason on the card, the fields kept.
    assert '<div class="notice err" role="alert">' in answer.text
    assert 'aria-invalid="true"' not in answer.text
    assert 'name="email" value="x@example.org"' in answer.text
    assert 'value="Kept"' in answer.text and 'value="imap.example.org"' in answer.text
    assert "secret-pw" not in str(answer.url)
    assert "secret-pw" not in answer.text


def test_the_settings_as_the_form_sent_them() -> None:
    from benethos_mailbox_service.web.pages.routes.accounts import _submitted

    form = FormData([("host", "imap.a.org"), ("port", ""), ("username", "me")])
    assert _submitted(form) == {"host": "imap.a.org", "port": None, "username": "me"}
    # A form that sends only the name removes nothing.
    assert _submitted(FormData([("display_name", "x")])) == {}
    # A choice at its default is no change where nothing is stored.
    default = FormData([("smtp_security", "tls")])
    assert _submitted(default) == {}
    assert _submitted(default, {"smtp_security": "starttls"}) == {
        "smtp_security": "tls"
    }
    other = FormData([("smtp_security", "starttls")])
    assert _submitted(other) == {"smtp_security": "starttls"}


def test_the_form_shows_the_settings(ui: TestClient, client: TestClient) -> None:
    created = client.post(
        "/v1/accounts",
        json={
            "provider": "memory",
            "email": "s@example.org",
            "settings": {"host": "imap.example.org", "smtp_host": "smtp.example.org"},
        },
    ).json()
    page = ui.get(f"/ui/accounts/{created['id']}").text
    assert 'name="host" value="imap.example.org"' in page
    assert 'name="smtp_host" value="smtp.example.org"' in page


def test_accounts_filter_by_address_provider_and_status(
    ui: TestClient, services: Services, account_id: str
) -> None:
    from ...conftest import create_account

    create_account(services.accounts, "memory", "two@example.org")
    by_address = ui.get("/ui/accounts", params={"address": "TWO@"}).text
    assert "two@example.org" in by_address and "me@example.com" not in by_address
    by_status = ui.get("/ui/accounts", params={"status": "needs_reauth"}).text
    assert "No account matches." in by_status
    by_provider = ui.get("/ui/accounts", params={"provider": "memory"}).text
    assert "two@example.org" in by_provider and "Provider: Memory" in by_provider
    assert "Filter:" in ui.get("/ui/accounts", params={"provider": "pigeon"}).text


def test_a_refused_change_keeps_what_was_typed(
    ui: TestClient, client: TestClient
) -> None:
    created = client.post(
        "/v1/accounts",
        json={
            "provider": "memory",
            "email": "c@example.org",
            "settings": {"host": "imap.example.org"},
        },
    ).json()
    url = f"/ui/accounts/{created['id']}"
    # Here the keys do not exist yet, so a new password cannot be stored.
    refused = post(
        ui,
        url,
        {
            "display_name": "Kept",
            "host": "imap2.example.org",
            "port": "10993",
            "password": "secret-pw",
        },
    )
    assert refused.status_code == 400
    assert 'class="notice err"' in refused.text
    assert 'name="display_name" value="Kept"' in refused.text
    assert 'name="host" value="imap2.example.org"' in refused.text
    assert 'value="10993"' in refused.text
    assert "secret-pw" not in refused.text
    assert 'name="host" value="imap.example.org"' in ui.get(url).text


def test_accounts_page_by_address(
    ui: TestClient, services: Services, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from benethos_mailbox_service.web.pages.routes import accounts

    from ...conftest import create_account

    monkeypatch.setattr(accounts, "PAGE_SIZE", 2)
    for email in ("zed@example.org", "a@example.net"):
        create_account(services.accounts, "memory", email)
    first = ui.get("/ui/accounts").text
    assert "a@example.net" in first and "me@example.com" in first
    assert "zed@example.org" not in first
    on = re.search(r'href="([^"]*cursor=[^"]*)">Next', first)
    assert on is not None
    second = ui.get(html.unescape(on.group(1))).text
    assert "zed@example.org" in second and "a@example.net" not in second
    assert ">First</a>" in second
    # The search narrows in the page only while the list fits on one.
    assert "data-narrow=" not in first and "data-narrow=" not in second
    monkeypatch.setattr(accounts, "PAGE_SIZE", 3)
    assert 'data-narrow="#accounts-table tbody tr"' in ui.get("/ui/accounts").text


def test_an_account_without_its_oauth_app_keeps_every_page_open(
    ui: TestClient, services: Services
) -> None:
    """Its adapter cannot be built: the dots of the sidebar, the list and
    its page still open, it needs attention, and it can be removed."""
    services.repositories.accounts.add(
        Account(id="acc_gmail", provider=ProviderType.GMAIL, email="g@example.com")
    )
    for path in ("/ui", "/ui/accounts", "/ui/accounts/acc_gmail", "/ui/webhooks"):
        page = ui.get(path)
        assert page.status_code == 200, (path, page.text)
    listed = ui.get("/ui/accounts").text
    assert "cannot be used" in listed
    assert "no OAuth app for gmail" in listed
    [health] = services.status.status(ADMIN).accounts
    assert health.attention
    assert not health.synced
    assert "Account removed" in post(ui, "/ui/accounts/acc_gmail/delete").text
    assert services.repositories.accounts.list() == []


def test_a_page_opens_when_the_dots_cannot_be_told(
    ui: TestClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(access: Any) -> None:
        raise NotSupportedError("no adapter")

    monkeypatch.setattr(services.status, "attention", fails)
    assert ui.get("/ui/accounts").status_code == 200
    assert ui.get("/ui/accounts/acc_unknown").status_code == 404


@pytest.mark.usefixtures("master_key")
def test_a_refused_connect_shows_no_secret(
    ui: TestClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A server's refusal may echo the password typed: shown redacted."""
    services.vault.initialize()

    async def refused(self: MemoryProvider) -> None:
        raise ProviderAuthError("login failed for secret-pw")

    monkeypatch.setattr(MemoryProvider, "verify", refused)
    answer = post(
        ui,
        "/ui/accounts",
        {
            "email": "c@example.org",
            "provider": "memory",
            "host": "imap.example.org",
            "password": "secret-pw",
        },
    )
    assert "login failed for" in answer.text
    assert "secret-pw" not in answer.text


def test_a_list_names_itself_once_and_its_count_in_the_card(
    ui: TestClient, account_id: str
) -> None:
    page = ui.get("/ui/accounts").text
    assert "<h1>Accounts</h1>" in page
    assert "<h2>Accounts</h2>" not in page
    assert "<h2>1 account</h2>" in page
    assert "<h2>1 user</h2>" in ui.get("/ui/users").text


def test_an_empty_display_name_is_left_out(ui: TestClient, account_id: str) -> None:
    page = ui.get(f"/ui/accounts/{account_id}").text
    facts = page[: page.index('<label for="f-display_name"')]
    assert "Display name" not in facts
