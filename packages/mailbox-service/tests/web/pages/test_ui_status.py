"""The state of the service in the configuration UI: on the overview,
in the accounts list and as dots in the sidebar, since the status page
went. And the recovery key."""

from __future__ import annotations

import logging
import re

import anyio
import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import (
    AccountStatus,
    Grant,
    ProviderType,
    WebhookCreate,
)
from benethos_mailbox_service.data.secrets import encode_recovery
from benethos_mailbox_service.errors import MailboxServiceError

from ...conftest import ADMIN, CHEAP, UI_PASSWORD, browser_user, create_account
from ...pop3_fake import FakePop3Server
from ...ui_helpers import post, queue_mail, sign_in, signed_in


def failed_sync(services: Services, account_id: str, server: FakePop3Server) -> None:
    """The account's last sync failed: its server refused the login for now."""
    server.login_refusal = b"-ERR [SYS/TEMP] try again later"
    with pytest.raises(MailboxServiceError):
        anyio.run(services.sync.sync_account, account_id)


def test_the_overview_names_the_worker_and_no_status_page_is_left(
    ui: TestClient,
) -> None:
    page = ui.get("/ui").text
    assert "<dt>Sync worker</dt>" in page and "switched off" in page
    # Without the worker no account syncs by itself.
    assert "and syncs" not in page
    assert 'href="/ui/status"' not in page
    assert ui.get("/ui/status").status_code == 404


def test_the_accounts_list_says_when_each_synced(
    pop3_services: Services, pop3_account_id: str, pop3_server: FakePop3Server
) -> None:
    """A memory account, which no pass keeps, and a POP3 account."""
    create_account(pop3_services.accounts, ProviderType.MEMORY, "anna@example.com")
    ui = signed_in(pop3_services)
    page = ui.get("/ui/accounts").text
    assert "<th>Last sync</th>" in page and "not synced" in page
    failed_sync(pop3_services, pop3_account_id, pop3_server)
    failed = ui.get("/ui/accounts").text
    assert '<span class="tag bad"' in failed
    assert "the mail server refused the login for now" in failed


def _outbox_cell(page: str, account_id: str) -> str:
    """The Outbox cell of the account's row in the accounts list."""
    row = page[page.index(f'href="/ui/accounts/{account_id}" data-narrow-text') :]
    cells = re.findall(r"<td[^>]*>(.*?)</td>", row[: row.index("</tr>")], re.S)
    return cells[3]


def test_the_accounts_list_names_the_sends_that_wait(
    ui: TestClient, services: Services, account_id: str
) -> None:
    """A count that links to the outbox at its state, nothing without a
    send."""
    other = create_account(services.accounts, ProviderType.MEMORY, "anna@example.com")
    queue_mail(ui, account_id)
    page = ui.get("/ui/accounts").text
    assert "<th>Outbox</th>" in page
    outbox = f"/ui/accounts/{account_id}/outbox"
    assert _outbox_cell(page, account_id) == (
        f'<span class="sub"><a href="{outbox}?state=queued">1 send waiting</a></span> '
    )
    assert _outbox_cell(page, other.id) == ""


def test_the_accounts_list_names_the_sends_as_text_to_whom_may_not_open_them(
    ui: TestClient, services: Services, account_id: str
) -> None:
    queue_mail(ui, account_id)
    ui.cookies.clear()
    sign_in(
        ui,
        *browser_user(services, Grant(accounts=[account_id], allow=["accounts.read"])),
    )
    assert ui.get(f"/ui/accounts/{account_id}/outbox").status_code == 403
    cell = _outbox_cell(ui.get("/ui/accounts").text, account_id)
    assert cell == '<span class="sub">1 send waiting</span> '


@pytest.mark.usefixtures("master_key")
def test_the_overview_names_the_figures_of_the_service_for_metrics(
    ui: TestClient,
    services: Services,
    account_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The webhooks of every user and the times the database went away,
    as the domain counts them. Not for a user without the right."""
    services.vault.initialize()
    made = services.webhooks.create_webhook(
        ADMIN, WebhookCreate(url="https://hooks.example.com/mail")
    )
    services.webhooks.create_webhook(
        ADMIN, WebhookCreate(url="https://hooks.example.com/other")
    )
    record = services.repositories.webhooks.get(made.id)
    services.repositories.webhooks.update(
        made.id, record.delivery, last_delivery_at=None, last_error="answered 503"
    )
    monkeypatch.setattr(services.status, "_outages", lambda: 3)
    page = ui.get("/ui").text
    card = page[page.index("Service") :]
    assert "<dt>Webhooks of all users</dt><dd>2, 1 failing</dd>" in card
    assert "<dt>Database outages</dt><dd>3 since the service started</dd>" in card
    ui.cookies.clear()
    sign_in(
        ui,
        *browser_user(services, Grant(accounts=[account_id], allow=["accounts.read"])),
    )
    page = ui.get("/ui").text
    assert "<dt>Sync worker</dt>" in page
    assert "Webhooks of all users" not in page and "Database outages" not in page


def test_a_dot_marks_accounts_and_webhooks_that_need_a_look(
    ui: TestClient, services: Services, account_id: str
) -> None:
    dot = '<span class="dot" role="img" aria-label="needs a look"'
    assert dot not in ui.get("/ui").text
    services.repositories.accounts.set_status(account_id, AccountStatus.NEEDS_REAUTH)
    page = ui.get("/ui").text
    accounts = page[page.index('href="/ui/accounts"') :]
    assert accounts.index(dot) < accounts.index("</a>")


def test_no_dot_for_whom_may_not_see_the_status(
    pop3_services: Services, pop3_account_id: str, pop3_server: FakePop3Server
) -> None:
    failed_sync(pop3_services, pop3_account_id, pop3_server)
    reader = signed_in(
        pop3_services, Grant(accounts=[pop3_account_id], allow=["mail.read"])
    )
    assert 'class="dot"' not in reader.get("/ui").text


@pytest.mark.usefixtures("master_key")
def test_the_recovery_key_after_the_password(
    ui: TestClient, services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    services.vault.initialize()
    assert 'href="/ui/recovery-key"' in ui.get("/ui").text
    page = ui.get("/ui/recovery-key").text
    assert 'name="password" type="password"' in page and "<code" not in page
    # Without a second factor the password alone does.
    assert 'name="code"' not in page

    wrong = post(ui, "/ui/recovery-key", {"password": "not the password at all"})
    assert "Your password is not right." in wrong.text and "<code" not in wrong.text

    with caplog.at_level(logging.INFO):
        shown = post(ui, "/ui/recovery-key", {"password": UI_PASSWORD})
    key = re.search(r'<code class="secret"[^>]*>([^<]+)</code>', shown.text)
    assert key is not None
    assert key.group(1) == encode_recovery(services.vault.master_key())
    assert "was shown the recovery key in the UI" in caplog.text
    assert key.group(1) not in caplog.text
    # Once: the next visit asks again.
    assert key.group(1) not in ui.get("/ui/recovery-key").text


@pytest.mark.usefixtures("master_key")
def test_the_recovery_key_is_for_admin_alone(
    app_client: TestClient, services: Services
) -> None:
    services.vault.initialize()
    sign_in(
        app_client,
        *browser_user(services, service=["users.manage"]),
    )
    assert 'href="/ui/recovery-key"' not in app_client.get("/ui").text
    assert app_client.get("/ui/recovery-key").status_code == 403
    refused = post(app_client, "/ui/recovery-key", {"password": UI_PASSWORD})
    assert "missing right" in refused.text and "<code" not in refused.text


def test_the_overview_reads_each_accounts_health_once(
    ui: TestClient, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The card, its figures and the dots of the page all show the health
    # of the accounts: one GET reads it once per account.
    from benethos_mailbox_service.domain.system import StatusService
    from benethos_mailbox_service.web.pages.session import RELOAD_HEADER

    read: list[str] = []
    real = StatusService._measure

    def counted(self: StatusService, account: str) -> object:
        read.append(account)
        return real(self, account)

    monkeypatch.setattr(StatusService, "_measure", counted)
    page = ui.get("/ui")
    assert page.status_code == 200
    assert read == [account_id]
    # The card reloading itself as well.
    read.clear()
    reload = ui.get("/ui", headers={RELOAD_HEADER: "1"})
    assert reload.status_code == 200
    assert read == [account_id]


@pytest.mark.parametrize("interval", [0, 300])
def test_all_is_well_names_the_sync_while_the_worker_runs(interval: int) -> None:
    settings = Settings(storage="memory", sync_interval=interval)
    services = build_services(settings, password_hasher=CHEAP)
    create_account(services.accounts, ProviderType.MEMORY, "me@example.com")
    page = signed_in(services).get("/ui").text
    assert "All is well: every account is connected" in page
    assert ("and syncs, every webhook delivers." in page) is (interval > 0)
