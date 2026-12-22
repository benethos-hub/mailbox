"""A role imported into a form of rights, in a browser: Import posts
the form even with a required field left empty, what was typed stays,
the cursor stands in the first imported row, and the loaded rows come
back with a refused Save."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant

from ..conftest import ADMIN, browser_user
from .conftest import apart, served, sign_in, violations


def _import(page: Page, role: str) -> None:
    """``role`` chosen right of Add a grant, and imported."""
    page.get_by_label("From a role").select_option(role)
    page.get_by_role("button", name="Import").click()


def test_a_role_loads_into_the_form_of_a_new_user_and_of_a_new_role(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["admin"]))
    services.roles.create_role(
        ADMIN, "tpl", [Grant(accounts=[], allow=["drafts"], folders=["inbox"])]
    )
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/users/new")
        # The name is required: the import posts the form without it.
        _import(page, "tpl")
        expect(page.get_by_text("The role tpl is loaded")).to_be_visible()
        # The cursor stands in the first imported row.
        expect(page.locator('input[name="g0_accounts"][value="*"]')).to_be_focused()
        loaded = page.locator('input[name="g0_loaded"]')
        expect(loaded).to_have_value("tpl")
        expect(page.locator('input[name="g0_folders"]').first).to_have_value("inbox")
        expect(
            page.get_by_text("From the role tpl: choose its accounts.")
        ).to_be_visible()
        page.fill("#f-name", "anna")
        page.get_by_role("button", name="Create").click()
        expect(page.get_by_text("Each grant needs its accounts")).to_be_visible()
        expect(page.locator("#f-name")).to_have_value("anna")
        expect(loaded).to_have_value("tpl")
        assert services.auth.user_named("anna") is None
        assert violations(page) == []
        page.goto(f"{base}/ui/roles/new")
        page.fill("#f-id", "helper")
        _import(page, "tpl")
        expect(page.get_by_text("The role tpl is loaded")).to_be_visible()
        expect(page.locator("#f-id")).to_have_value("helper")
        page.get_by_role("button", name="Create").click()
        expect(page.get_by_text("Role helper created.")).to_be_visible()
        assert services.roles.get_role(ADMIN, "helper").grants == [
            Grant(accounts=[], allow=["drafts"], folders=["inbox"])
        ]
        assert violations(page) == []


def test_enter_in_a_field_means_the_form_s_own_button(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["admin"]))
    services.roles.create_role(ADMIN, "tpl", [Grant(accounts=[], allow=["drafts"])])
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/users/new")
        page.fill("#f-name", "anna")
        page.press("#f-name", "Enter")
        expect(page.get_by_text("anna created.")).to_be_visible()
        expect(page.get_by_text("is loaded")).to_have_count(0)
        # A new API user lands where its token is made, its name on the
        # tab Settings, in the card Name and description.
        sections = page.get_by_role("navigation", name="Sections")
        sections.get_by_role("link", name="Settings", exact=True).click()
        page.fill("#f-about-name", "Anna B")
        page.press("#f-about-name", "Enter")
        expect(page.get_by_text("Saved.")).to_be_visible()
        assert services.auth.user_named("Anna B") is not None
        page.goto(f"{base}/ui/roles/new")
        page.fill("#f-id", "helper")
        page.press("#f-id", "Enter")
        expect(page.get_by_text("Role helper created.")).to_be_visible()
        assert violations(page) == []


def test_a_template_adds_and_empty_form_asks_first(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(lambda: browser_user(services, service=["admin"]))
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/roles/new")
        empty = page.get_by_role("button", name="Empty form")
        dialog = page.locator("dialog#confirm")
        # Nothing typed: Empty form asks nothing.
        with page.expect_navigation():
            empty.click()
        expect(page.locator("#f-id")).to_have_value("")
        expect(dialog).to_be_hidden()
        page.fill("#f-id", "helpers")
        page.get_by_role("button", name="Reader").click()
        expect(page.get_by_text("The template Reader is added")).to_be_visible()
        expect(page.locator("#f-id")).to_have_value("helpers")
        empty.click()
        expect(dialog).to_be_visible()
        expect(page.locator("#confirm-title")).to_have_text(
            "Drop what was typed and start with an empty form?"
        )
        page.click("dialog#confirm button[value=cancel]")
        expect(page.locator("#f-id")).to_have_value("helpers")
        empty.click()
        with page.expect_navigation():
            page.click("#confirm-ok")
        expect(page.locator("#f-id")).to_have_value("")
        assert page.url == f"{base}/ui/roles/new"
        assert violations(page) == []
