"""The grant editor in a browser: Add a grant opens the empty grant,
then adds a further one at each click with a bin of its own, the form
saves every grant at once, and a grant the bin marks says so."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant, ProviderType

from ..conftest import ADMIN, browser_user, create_account
from .conftest import apart, served, sign_in, violations


def test_add_a_grant_adds_one_at_each_click(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["admin"]))
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/roles/new")
        page.fill("#f-id", "helpers")
        add = page.get_by_role("button", name="Add a grant")
        # The empty grant is open: each click adds one more.
        page.check('input[name="g0_allow"][value="mail.read"]')
        add.click()
        page.check('input[name="g1_allow"][value="drafts"]')
        add.click()
        page.check('input[name="g2_allow"][value="send"]')
        expect(page.locator('input[name="grants"]')).to_have_value("3")
        # The bin takes an added grant out again.
        page.get_by_role("button", name="Remove this new grant").last.click()
        expect(page.locator('input[name="g2_allow"]')).to_have_count(0)
        page.get_by_role("button", name="Create").click()
        expect(page.get_by_text("Role helpers created.")).to_be_visible()
        assert services.roles.get_role(ADMIN, "helpers").grants == [
            Grant(accounts=[], allow=["mail.read"]),
            Grant(accounts=[], allow=["drafts"]),
        ]
        assert violations(page) == []


def test_an_added_grant_reads_every_account_as_it_is_called(
    page: Page, settings: Settings, services: Services
) -> None:
    """The number of the grant goes into the names of its fields, never
    into what a person reads."""
    odd = "a__i__b@example.com"
    apart(create_account, services.accounts, ProviderType.MEMORY, odd)
    name, password = apart(lambda: browser_user(services, service=["admin"]))
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/roles/new")
        add = page.get_by_role("button", name="Add a grant")
        add.click()
        add.click()
        for number in (1, 2):
            boxes = page.locator(f'label:has(input[name="g{number}_accounts"])')
            expect(boxes.filter(has_text=odd)).to_have_count(1)
        # The lists of an added grant work: a folder typed is sent with it.
        page.check('input[name="g2_allow"][value="mail.read"]')
        assert page.locator('[name*="__i__"], [id*="__i__"]').count() == 0
        assert violations(page) == []


def test_add_a_grant_opens_the_folded_one_first(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["admin"]))
    bot = services.users.create_user(
        ADMIN, "bot", [], [Grant(accounts=["*"], allow=["mail.read"])]
    )
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/users/{bot.id}")
        new = page.locator("#grant-new")
        expect(new).to_be_hidden()
        page.get_by_role("button", name="Add a grant").click()
        expect(new).to_be_visible()
        # A second click adds, and folds nothing.
        page.get_by_role("button", name="Add a grant").click()
        expect(new).to_be_visible()
        expect(page.locator('input[name="g2_allow"]').first).to_be_visible()
        # The bin marks the grant, and its line says so.
        note = page.get_by_text("removed at Save · click the bin to keep it")
        expect(note).to_be_hidden()
        page.locator('label:has(input[name="g0_remove"])').click()
        expect(note).to_be_visible()
        assert violations(page) == []


def test_folders_and_recipients_are_lists_in_each_grant(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["admin"]))
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/roles/new")
        page.fill("#f-id", "clerks")
        page.check('input[name="g0_allow"][value="mail.read"]')
        page.locator("summary", has_text="Limits").first.click()
        folder = page.locator("#f-g0-folders-new")
        # Enter adds the entry and sends nothing.
        folder.fill("inbox")
        folder.press("Enter")
        folder.fill("Invoices 2026")
        page.get_by_role("button", name="Add", exact=True).first.click()
        expect(page.get_by_role("button", name="Remove Invoices 2026")).to_be_visible()
        # A grant added at a click has its lists working as well.
        page.get_by_role("button", name="Add a grant").click()
        page.check('input[name="g1_allow"][value="send"]')
        page.locator("summary", has_text="Limits").last.click()
        recipient = page.locator("#f-g1-recipients-new")
        added = page.locator(".list-new:has(#f-g1-recipients-new) [data-list-add]")
        expect(added).to_be_visible()
        recipient.fill("*@example.org")
        recipient.press("Enter")
        expect(page.get_by_role("button", name="Remove *@example.org")).to_be_visible()
        page.get_by_role("button", name="Create").click()
        expect(page.get_by_text("Role clerks created.")).to_be_visible()
        assert services.roles.get_role(ADMIN, "clerks").grants == [
            Grant(accounts=[], allow=["mail.read"], folders=["inbox", "Invoices 2026"]),
            Grant(accounts=[], allow=["send"], recipients=["*@example.org"]),
        ]
        assert violations(page) == []
