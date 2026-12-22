"""The webhook pages of the configuration UI."""

from __future__ import annotations

import re
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import CHANGE_KINDS, Grant
from benethos_mailbox_service.data.storage import Attempt
from benethos_mailbox_service.web.pages.words import WEBHOOK_EVENT

from ...conftest import browser_user
from ...ui_helpers import post, sign_in

# The vault needs its key before the services are built.
pytestmark = pytest.mark.usefixtures("master_key")
URL = "https://hooks.example.com/mail"


@pytest.fixture
def ready(ui: TestClient, services: Services) -> TestClient:
    """The admin's browser, with a vault that can seal a secret."""
    services.vault.initialize()
    return ui


def create(ui: TestClient, **fields: str | list[str]) -> str:
    """A webhook made in the UI. The path of its page."""
    data = {"url": URL, "events": ["message.created"], "every": "1", **fields}
    answer = post(ui, "/ui/webhooks", data, follow_redirects=False)
    assert answer.status_code == 303
    location: str = answer.headers["location"]
    assert location.startswith("/ui/webhooks/whk_"), location
    return location


def test_create_shows_the_secret_once(ready: TestClient) -> None:
    form = ready.get("/ui/webhooks/new").text
    assert 'name="events" value="message.sent" checked' in form
    page = create(ready)
    shown = ready.get(page).text
    assert "Webhook created." in shown and "shown this once" in shown
    secret = re.search(r'<code class="secret"[^>]*>([^<]+)</code>', shown)
    assert secret is not None
    again = ready.get(page).text
    assert secret.group(1) not in again and URL in again
    assert "Nothing posted yet." in again


def test_the_list_names_the_state(
    ready: TestClient, services: Services, account_id: str
) -> None:
    page = create(ready, every="", accounts=account_id)
    webhook_id = page.rpartition("/")[2]
    listed = ready.get("/ui/webhooks").text
    assert f'href="{page}"' in listed and "me@example.com" in listed
    # Nothing posted yet is no state of ok.
    assert '<span class="tag">not tried yet</span>' in listed
    assert '<span class="tag ok">ok</span>' not in listed
    repository = services.repositories.webhooks
    record = repository.get(webhook_id)
    repository.update(
        webhook_id,
        record.delivery,
        last_delivery_at=None,
        last_error="the receiver answered 503",
    )
    repository.add_attempt(
        Attempt(
            webhook_id,
            "dlv_1",
            datetime(2026, 9, 27, 12, tzinfo=UTC),
            3,
            503,
            "the receiver answered 503",
        ),
        keep=20,
    )
    assert "the receiver answered 503" in ready.get("/ui/webhooks").text
    detail = ready.get(page).text
    assert "<h2>Last deliveries</h2>" in detail and ">503</span>" in detail
    # The overview names it too, with a link to it.
    assert f'href="{page}"' in ready.get("/ui").text


def test_a_webhook_needs_its_accounts(ready: TestClient) -> None:
    answer = post(ready, "/ui/webhooks", {"url": URL, "events": "message.created"})
    assert "Choose the accounts, or every account." in answer.text
    answer = post(ready, "/ui/webhooks", {"url": "ftp://x", "every": "1"})
    assert answer.status_code == 400
    assert 'class="notice err"' in answer.text


def test_a_refused_webhook_keeps_what_was_typed(
    ready: TestClient, account_id: str
) -> None:
    answer = post(
        ready,
        "/ui/webhooks",
        {"url": "ftp://x", "events": "message.deleted", "accounts": account_id},
    )
    assert answer.status_code == 400
    assert 'name="url" type="url" value="ftp://x"' in answer.text
    assert 'value="message.deleted" checked' in answer.text
    assert 'value="message.created" checked' not in answer.text
    assert 'name="every" value="1" data-every="1" checked' not in answer.text
    assert f'value="{account_id}" checked' in answer.text


def test_remove(ready: TestClient) -> None:
    page = create(ready)
    removed = post(ready, f"{page}/delete")
    assert "Webhook removed." in removed.text and URL not in removed.text
    assert ready.get(page).status_code == 404


def test_hidden_without_the_right(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    sign_in(
        app_client,
        *browser_user(services, Grant(accounts=[account_id], allow=["mail.read"])),
    )
    assert 'href="/ui/webhooks"' not in app_client.get("/ui").text
    assert app_client.get("/ui/webhooks").status_code == 403
    assert app_client.get("/ui/webhooks/new").status_code == 403


def test_webhooks_filter_by_url_account_and_state(
    ready: TestClient, account_id: str
) -> None:
    every_account = "https://a.example.com/hook"
    one_account = "https://b.example.com/hook"
    create(ready, url=every_account)
    create(ready, url=one_account, every="", accounts=account_id)
    by_url = ready.get("/ui/webhooks", params={"url": "A.EXAMPLE"}).text
    assert every_account in by_url and one_account not in by_url
    by_account = ready.get("/ui/webhooks", params={"account": account_id}).text
    # Every account includes this one.
    assert every_account in by_account and one_account in by_account
    failing = ready.get("/ui/webhooks", params={"failing": "1"}).text
    assert "No webhook matches." in failing


# --- change and a new secret ------------------------------------------------------


def test_the_change_card_shows_the_webhook_and_saves_it(
    ready: TestClient, services: Services, account_id: str
) -> None:
    page = create(ready)
    shown = ready.get(page).text
    assert "<h2>Change</h2>" in shown
    assert f'name="url" type="url" value="{URL}"' in shown
    assert 'name="events" value="message.created" checked' in shown
    assert 'name="events" value="message.sent" />' in shown
    saved = post(
        ready,
        page,
        {
            "url": "https://other.example.org/x",
            "events": "message.sent",
            "accounts": account_id,
        },
    )
    assert "Saved." in saved.text
    [hook] = services.webhooks.list_webhooks(services.auth.access_of(_admin(services)))
    assert hook.url == "https://other.example.org/x"
    assert hook.events == ["message.sent"] and hook.accounts == [account_id]


def test_a_refused_change_keeps_what_was_typed(ready: TestClient) -> None:
    page = create(ready)
    refused = post(
        ready, page, {"url": "ftp://nowhere", "events": "message.sent", "every": "1"}
    )
    assert refused.status_code == 400
    assert 'value="ftp://nowhere"' in refused.text
    nothing = post(ready, page, {"url": URL, "events": "message.sent"})
    assert "Choose the accounts, or every account." in nothing.text


def test_a_new_secret_after_a_question_shown_once(
    ready: TestClient, services: Services
) -> None:
    page = create(ready)
    first = re.search(r'<code class="secret"[^>]*>([^<]+)</code>', ready.get(page).text)
    assert first is not None
    shown = ready.get(page).text
    assert 'data-confirm="Make a new signing secret?' in shown
    renewed = post(ready, f"{page}/secret")
    assert "New secret made. The one before stops at once." in renewed.text
    second = re.search(r'<code class="secret"[^>]*>([^<]+)</code>', renewed.text)
    assert second is not None and second.group(1) != first.group(1)
    assert second.group(1) not in ready.get(page).text


def _admin(services: Services) -> str:
    user = services.auth.user_named("admin")
    assert user is not None
    return user.id


def test_the_form_chooses_every_account_or_only_these(
    ready: TestClient, account_id: str
) -> None:
    """Two choices, the boxes under the second. Both at once, as a page
    without the script can send them, are refused and keep the boxes."""
    page = ready.get("/ui/webhooks/new").text
    assert 'name="every" value="1" data-every="1" checked' in page
    assert 'name="every" value="0" data-every="0" />' in page
    assert "Only these" in page
    both = post(
        ready,
        "/ui/webhooks",
        {"url": URL, "events": "message.created", "every": "1", "accounts": account_id},
    )
    assert both.status_code == 400
    assert "Choose every account or only the ticked ones" in both.text
    assert f'value="{account_id}" checked' in both.text
    only = create(ready, every="0", accounts=account_id)
    assert 'name="every" value="0" data-every="0" checked' in ready.get(only).text


def test_each_event_says_what_it_tells(ready: TestClient) -> None:
    page = ready.get("/ui/webhooks/new").text
    assert (
        '<span class="mono">message.send_unknown</span> <span class="right-words">'
        "a send from the outbox may or may not have gone out</span>" in page
    )
    assert page.count('<span class="right-words">') == len(CHANGE_KINDS)
    assert set(WEBHOOK_EVENT) == set(CHANGE_KINDS)


def test_a_webhook_page_before_and_after_its_first_post(
    ready: TestClient, services: Services
) -> None:
    page = create(ready)
    webhook_id = page.rpartition("/")[2]
    shown = ready.get(page).text
    assert "<h2>Your new signing secret</h2>" in shown
    assert shown.count("Signing secret</h2>") == 1
    assert '<span class="tag">not tried yet</span>' in shown
    repository = services.repositories.webhooks
    at = datetime(2026, 9, 27, 12, tzinfo=UTC)
    repository.update(
        webhook_id,
        repository.get(webhook_id).delivery,
        last_delivery_at=at,
        last_error=None,
    )
    delivery = "dlv_the-whole-id-of-one-delivery"
    repository.add_attempt(Attempt(webhook_id, delivery, at, 2, 200, None), keep=20)
    after = ready.get(page).text
    assert '<span class="tag ok">ok</span>' in after
    # The whole id, for Copy and as the title, the stylesheet cuts it.
    assert (
        f'<span class="clip" id="delivery-1" title="{delivery}">{delivery}</span>'
        in after
    )
    assert 'data-copy="delivery-1" title="Copy the delivery id"' in after
