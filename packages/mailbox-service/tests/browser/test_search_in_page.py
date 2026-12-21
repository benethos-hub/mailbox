"""The search in the page, on the pages that show all their rows at
once: Settings, Accounts and Webhooks. With the script the field
narrows the rows as it is typed and nothing is loaded, so a change
typed on Settings stays. A link with a search still searches on the
server."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Account, ProviderType, WebhookCreate

from ..conftest import ADMIN, admin_access, browser_admin
from .conftest import apart, served, sign_in, violations

# The vault needs a key to seal the secret of a webhook.
pytestmark = pytest.mark.usefixtures("master_key")


def _loads(page: Page) -> list[str]:
    """The pages the browser loads from now on."""
    loaded: list[str] = []
    page.on("framenavigated", lambda frame: loaded.append(frame.url))
    return loaded


def test_settings_narrow_in_the_page_and_keep_what_was_typed(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/settings?open=requests")
        loaded = _loads(page)
        page.locator('[data-setting="rate_limit_per_minute"] [data-value]').fill("7")
        search = page.locator("[data-narrow]")
        search.fill("audit")
        audit = page.locator("dt", has_text="Days an audit record is kept")
        expect(audit).to_be_visible()
        expect(page.locator("details#group-requests")).to_be_hidden()
        expect(page.locator("details#group-retention")).to_have_attribute("open", "")
        search.press("Enter")
        search.fill("no setting holds this")
        expect(page.get_by_text("No setting holds these words.")).to_be_visible()
        search.fill("")
        expect(page.locator("details#group-requests")).to_be_visible()
        expect(page.locator("[data-save-count]")).to_have_text("1 change")
        assert loaded == []
        assert violations(page) == []


def test_accounts_and_webhooks_narrow_by_address_and_url(
    page: Page, settings: Settings, services: Services
) -> None:
    services.vault.initialize()
    for at, name in enumerate(("anna", "bert", "carla")):
        services.repositories.accounts.add(
            Account(
                id=f"acc_{at}", provider=ProviderType.IMAP, email=f"{name}@example.org"
            )
        )
    name, password = apart(browser_admin, services)
    # A webhook is its owner's: made by the admin who signs in.
    (admin,) = services.users.list_users(ADMIN, name=name)
    for path in ("mail", "other"):
        services.webhooks.create_webhook(
            admin_access(admin.id, admin.name),
            WebhookCreate(url=f"https://hooks.example.org/{path}"),
        )
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/accounts")
        loaded = _loads(page)
        search = page.locator("[data-narrow]")
        search.fill("BERT")
        rows = page.locator("#accounts-table tbody tr")
        expect(rows.filter(visible=True)).to_have_count(1)
        expect(rows.filter(visible=True)).to_contain_text("bert@example.org")
        # The provider of a row is not its address.
        search.fill("imap")
        expect(rows.filter(visible=True)).to_have_count(0)
        expect(page.get_by_text("No account holds these words.")).to_be_visible()
        search.press("Enter")
        assert loaded == []
        page.goto(f"{base}/ui/webhooks")
        loaded = _loads(page)
        page.locator("[data-narrow]").fill("other")
        hooks = page.locator("#webhooks-table tbody tr")
        expect(hooks.filter(visible=True)).to_have_count(1)
        assert loaded == []
        # A link with a search searches on the server, and Search loads
        # from there.
        page.goto(f"{base}/ui/webhooks?url=mail")
        expect(hooks).to_have_count(1)
        page.locator("[data-narrow]").fill("other")
        with page.expect_navigation():
            page.locator("[data-narrow]").press("Enter")
        expect(hooks).to_have_count(1)
        expect(hooks).to_contain_text("/other")
        assert violations(page) == []
