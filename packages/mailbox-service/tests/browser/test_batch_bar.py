"""The bar for ticked rows, in a browser: it counts the ticks, Apply
waits for a tick and a choice, the box in the head shows all, none or
some ticked, and the question names the choice and the count, red for
what removes."""

from __future__ import annotations

from playwright.sync_api import Page, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import (
    Folder,
    FolderRole,
    Grant,
    ProviderType,
)

from ..conftest import (
    ADMIN,
    browser_admin,
    browser_user,
    create_account,
    memory_of,
    relearn,
)
from .conftest import apart, served, sign_in, violations


def _mixed(page: Page, selector: str) -> bool:
    return bool(page.eval_on_selector(selector, "box => box.indeterminate"))


def test_the_bar_on_users_counts_waits_and_asks_with_the_choice(
    page: Page, settings: Settings, services: Services
) -> None:
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    services.roles.create_role(
        ADMIN, "readers", [Grant(accounts=[account.id], allow=["drafts"])]
    )
    for name in ("first", "second"):
        apart(lambda name=name: browser_user(services, name=name))
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/users")
        bar = page.locator("#users-batch")
        apply = bar.locator('button[type="submit"]')
        head = '[data-tick-all][data-batch="users-batch"]'
        expect(bar.locator("[data-batch-count]")).to_have_text("None ticked")
        expect(page.locator("#f-users-action")).to_have_value("")
        expect(apply).to_be_disabled()
        page.check('input[name="user"][aria-label="Tick first"]')
        expect(bar.locator("[data-batch-count]")).to_have_text("1 ticked")
        assert _mixed(page, head)
        # A tick alone is not enough: the choice is still empty.
        expect(apply).to_be_disabled()
        page.select_option("#f-users-action", "disable")
        expect(apply).to_be_enabled()
        page.check(head)
        boxes = page.locator('input[name="user"][form="users-batch"]').count()
        expect(bar.locator("[data-batch-count]")).to_have_text(f"{boxes} ticked")
        assert not _mixed(page, head)
        page.uncheck(head)
        expect(apply).to_be_disabled()
        page.check('input[name="user"][aria-label="Tick first"]')
        page.check('input[name="user"][aria-label="Tick second"]')
        apply.click()
        dialog = page.locator("dialog#confirm")
        expect(dialog).to_be_visible()
        expect(page.locator("#confirm-title")).to_have_text("Disable 2 users?")
        expect(page.locator("#confirm-ok")).to_have_class("primary")
        page.click("dialog#confirm button[value=cancel]")
        page.select_option("#f-users-action", "take_role")
        page.select_option('#users-batch select[name="role"]', "readers")
        apply.click()
        expect(page.locator("#confirm-title")).to_have_text(
            "Take the role readers from 2 users?"
        )
        expect(page.locator("#confirm-ok")).to_have_class("danger solid")
        page.click("dialog#confirm button[value=cancel]")
        assert violations(page) == []


def test_the_bar_on_a_folder_counts_and_asks_red_for_delete(
    page: Page, settings: Settings, services: Services
) -> None:
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    memory_of(services, account.id).folders.append(
        Folder(id="trash", name="Trash", role=FolderRole.TRASH)
    )
    apart(relearn, services, account.id)
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/accounts/{account.id}/mail")
        bar = page.locator("#batch")
        apply = bar.locator('button[type="submit"]')
        expect(bar.locator("[data-batch-count]")).to_have_text("None ticked")
        expect(apply).to_be_disabled()
        page.locator('input[name="ids"]').first.check()
        expect(bar.locator("[data-batch-count]")).to_have_text("1 ticked")
        assert _mixed(page, '[data-tick-all][data-batch="batch"]')
        page.select_option("#f-batch-action", "delete")
        expect(apply).to_be_enabled()
        apply.click()
        expect(page.locator("#confirm-title")).to_have_text(
            "Delete 1 message for good?"
        )
        expect(page.locator("#confirm-text")).to_have_text("This cannot be undone.")
        expect(page.locator("#confirm-ok")).to_have_class("danger solid")
        page.click("dialog#confirm button[value=cancel]")
        # Move waits for its folder as well.
        page.select_option("#f-batch-action", "move")
        expect(apply).to_be_disabled()
        assert violations(page) == []


def _chosen_with_the_keyboard(page: Page, wanted: str) -> None:
    """The action chosen as a person does with the arrow keys: a change of
    the browser's own, after each listener of which it runs what was put
    off. One made from a script waits for them all."""
    choice = page.locator("#f-batch-action")
    choice.focus()
    down = [o for o in choice.locator("option").all_inner_texts()]
    for key in ["ArrowUp"] * len(down) + ["ArrowDown"] * len(down):
        if choice.input_value() == wanted:
            return
        choice.press(key)
    assert choice.input_value() == wanted


def test_the_bar_waits_for_the_folder_chosen_with_the_keyboard(
    page: Page, settings: Settings, services: Services
) -> None:
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/accounts/{account.id}/mail")
        bar = page.locator("#batch")
        apply = bar.locator('button[type="submit"]')
        folder = bar.locator('select[name="folder"]')
        page.locator('input[name="ids"]').first.check()
        _chosen_with_the_keyboard(page, "move")
        expect(folder).to_be_visible()
        expect(apply).to_be_disabled()
        folder.select_option(index=1)
        expect(apply).to_be_enabled()
        folder.select_option("")
        _chosen_with_the_keyboard(page, "read")
        expect(folder).to_be_hidden()
        expect(apply).to_be_enabled()
        assert violations(page) == []
