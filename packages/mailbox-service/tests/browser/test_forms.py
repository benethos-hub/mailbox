"""What the page's script does on the forms: fields that show only for a
choice, a form that takes long, which says that it works, and an
editor that asks before what was typed in it is left."""

from __future__ import annotations

import re

from playwright.sync_api import Dialog, Page, Request, Route, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Folder, FolderRole, ProviderType

from ..conftest import browser_admin, create_account, memory_of, relearn
from .conftest import apart, served, sign_in, violations


def test_the_one_time_password_box_shows_with_the_ui_alone(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/users/new")
        box = page.locator('input[name="one_time"]')
        expect(box).to_be_hidden()
        page.check('input[name="signs_in_to"][value="ui"]')
        expect(box).to_be_visible()
        expect(box).to_be_enabled()
        page.check('input[name="signs_in_to"][value="api"]')
        expect(box).to_be_hidden()
        expect(box).to_be_disabled()
        assert violations(page) == []


def test_delete_for_good_among_the_actions_asks_first(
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
        page.locator('input[name="ids"]').first.check()
        page.select_option("#f-batch-action", "delete")
        page.click('#batch button[type="submit"]')
        dialog = page.locator("dialog#confirm")
        expect(dialog).to_be_visible()
        expect(page.locator("#confirm-ok")).to_have_text("Delete for good")
        page.click("dialog#confirm button[value=cancel]")
        expect(dialog).to_be_hidden()
        page.select_option("#f-batch-action", "read")
        page.click('#batch button[type="submit"]')
        expect(page.get_by_text("1 message marked read.")).to_be_visible()
        assert violations(page) == []


def test_send_without_a_recipient_goes_unasked_and_asks_once_one_is_typed(
    page: Page, settings: Settings, services: Services
) -> None:
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/accounts/{account.id}/compose")
        # No content keeps the page: the service's refusal is not this test's.
        page.route(
            "**/compose",
            lambda route, request: (
                route.fulfill(status=204)
                if request.method == "POST"
                else route.continue_()
            ),
        )
        page.fill("#f-subject", "Hello")
        send = page.get_by_role("button", name="Send", exact=True)
        # No question: the form goes to the service, which names the field.
        with page.expect_request(lambda r: r.method == "POST"):
            send.click()
        expect(page.locator("dialog#confirm")).to_be_hidden()
        # The form stays busy with its post: a fresh one, a recipient typed.
        page.goto(f"{base}/ui/accounts/{account.id}/compose")
        page.fill("#f-cc", "someone@example.org")
        send.click()
        expect(page.locator("dialog#confirm")).to_be_visible()
        page.click("dialog#confirm button[value=cancel]")
        assert violations(page) == []


def test_a_form_that_takes_long_locks_and_posts_once(
    page: Page, settings: Settings, services: Services
) -> None:
    """Sign in, its answer held back: the form is busy, its button locked
    with a spinner, and a second submit posts nothing (pages.md 4.7)."""
    name, password = apart(browser_admin, services)
    posts: list[Request] = []

    def no_answer(route: Route) -> None:
        # 204: the browser stays on the page, as while the server works.
        posts.append(route.request)
        route.fulfill(status=204)

    with served(settings, services) as base:
        page.goto(f"{base}/ui/login")
        page.route("**/ui/login", no_answer)
        page.fill("#f-name", name)
        page.fill("#f-password", password)
        form = page.locator('form[action="/ui/login"]')
        button = form.locator('button[type="submit"]')
        button.click()
        expect(form).to_have_attribute("aria-busy", "true")
        expect(button).to_be_disabled()
        expect(button).to_have_class(re.compile(r"\bbusy\b"))
        page.evaluate("document.querySelector('form[data-busy]').requestSubmit()")
        page.wait_for_timeout(300)
        assert len(posts) == 1
        # Shown again from the history, the form is as it was.
        page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow'))")
        expect(button).to_be_enabled()
        expect(form).not_to_have_attribute("aria-busy", "true")
        expect(button).not_to_have_class(re.compile(r"\bbusy\b"))
        page.unroute("**/ui/login")
        button.click()
        page.wait_for_url(f"{base}/ui")
        assert violations(page) == []


def _asked(page: Page) -> list[str]:
    """The questions of the browser, each answered yes."""
    asked: list[str] = []

    def answer(dialog: Dialog) -> None:
        asked.append(dialog.type)
        dialog.accept()

    page.on("dialog", answer)
    return asked


def test_an_editor_with_something_typed_asks_before_it_is_left(
    page: Page, settings: Settings, services: Services
) -> None:
    """New user and the mail form ask before the page is left with what
    was typed, not when nothing was, nor on their own button (pages.md
    4.7)."""
    account = apart(
        create_account, services.accounts, ProviderType.MEMORY, "me@example.com"
    )
    asked = _asked(page)
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/users/new")
        page.click('a[href="/ui/log"]')
        page.wait_for_url(f"{base}/ui/log")
        assert asked == []
        page.goto(f"{base}/ui/users/new")
        page.fill("#f-name", "anna")
        page.click('a[href="/ui/log"]')
        page.wait_for_url(f"{base}/ui/log")
        assert asked == ["beforeunload"]
        # Its own button leaves without a question.
        page.goto(f"{base}/ui/users/new")
        page.fill("#f-name", "anna")
        page.click('form[action="/ui/users"] button.primary[type="submit"]')
        page.wait_for_load_state()
        assert asked == ["beforeunload"]
        page.goto(f"{base}/ui/accounts/{account.id}/compose")
        page.fill("#f-subject", "Hello")
        page.click('a[href="/ui/log"]')
        page.wait_for_url(f"{base}/ui/log")
        assert asked == ["beforeunload", "beforeunload"]
        assert violations(page) == []


def test_the_password_page_shows_and_checks_the_new_one(
    page: Page, settings: Settings, services: Services
) -> None:
    """Show reveals a new password and hides it again, and a repeat that
    differs is refused by the browser before anything is sent."""
    name, password = apart(browser_admin, services)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/password")
        new = page.locator("#f-new")
        repeat = page.locator("#f-repeat")
        show = page.locator('button[data-reveal="f-new"]')
        expect(new).to_have_attribute("type", "password")
        show.click()
        expect(new).to_have_attribute("type", "text")
        expect(show).to_have_attribute("aria-pressed", "true")
        show.click()
        expect(new).to_have_attribute("type", "password")
        page.fill("#f-current", password)
        new.fill("a long new passphrase")
        repeat.fill("a long new passphrase!")
        assert repeat.evaluate("field => field.validationMessage") != ""
        page.click('form[action="/ui/password"] button.primary')
        page.wait_for_timeout(300)
        assert page.url == f"{base}/ui/password"
        expect(page.locator(".notice.err")).to_have_count(0)
        repeat.fill("a long new passphrase")
        assert repeat.evaluate("field => field.validationMessage") == ""
        assert violations(page) == []
