"""What the page's script does on the forms: fields that show only for a
choice, a form that takes long, which says that it works, and an
editor that asks before what was typed in it is left."""

from __future__ import annotations

import re
import time

import pytest
from playwright.sync_api import Dialog, Page, Request, Route, expect

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import (
    Folder,
    FolderRole,
    Grant,
    ProviderType,
)
from benethos_mailbox_service.domain.rights import Access

from ..conftest import ADMIN, browser_admin, create_account, memory_of, relearn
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
        # Shown again from the history, the form is as it was.
        page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow'))")
        expect(button).to_be_enabled()
        expect(form).not_to_have_attribute("aria-busy", "true")
        expect(button).not_to_have_class(re.compile(r"\bbusy\b"))
        page.unroute("**/ui/login")
        button.click()
        page.wait_for_url(f"{base}/ui")
        # By now a second post would have come.
        assert len(posts) == 1
        assert violations(page) == []


def test_another_form_beside_an_editor_asks_before_it_is_sent(
    page: Page, settings: Settings, services: Services
) -> None:
    """The page's dialog asks, not the browser. Whoever stays has a page
    whose forms send again, and whoever leaves is not asked twice."""
    asked = _asked(page)
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/roles/new")
        page.fill("#f-id", "typed")
        form = page.locator('form[action="/ui/logout"]')
        button = form.locator('button[type="submit"]')
        dialog = page.locator("dialog#confirm")
        for _ in range(2):
            button.dispatch_event("click")
            expect(dialog).to_contain_text("Leave without saving?")
            page.click("#confirm-cancel")
            expect(dialog).to_be_hidden()
            expect(button).to_be_enabled()
            expect(form).not_to_have_attribute("aria-busy", "true")
        expect(page.locator("#f-id")).to_have_value("typed")
        button.dispatch_event("click")
        page.click("#confirm-ok")
        page.wait_for_url("**/ui/login*")
        assert asked == []
        assert violations(page) == []


def test_a_form_beside_an_editor_is_sent_once(
    page: Page,
    settings: Settings,
    services: Services,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The time zone beside a description typed: while the answer is on
    its way the form stays locked, and a second click sends nothing."""
    name, password = apart(browser_admin, services)
    [user] = [u for u in services.users.list_users(ADMIN) if u.name == name]
    arrived: list[str] = []
    real = services.zones.set_zone

    def slowly(access: Access, zone: str) -> str | None:
        arrived.append(zone)
        time.sleep(1.5)
        return real(access, zone)

    monkeypatch.setattr(services.zones, "set_zone", slowly)
    said: list[str] = []
    page.on("console", lambda message: said.append(message.text))
    asked = _asked(page)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/users/{user.id}?tab=settings")
        page.fill("#f-about-description", "typed")
        page.click('form[action="/ui/time-zone"] button[type="submit"]')
        expect(page.locator("dialog#confirm")).to_be_visible()
        # From within the page: Playwright waits for the answer first.
        page.evaluate(
            """() => {
              const form = document.querySelector('form[action="/ui/time-zone"]');
              const button = form.querySelector('button[type="submit"]');
              const leave = document.getElementById("confirm-ok");
              setTimeout(() => leave.click(), 50);
              setTimeout(() => {
                console.log("busy", form.getAttribute("aria-busy"), button.disabled);
                button.click();
                form.requestSubmit();
              }, 600);
            }"""
        )
        page.get_by_text("Times are now in").wait_for()
        assert "busy true true" in said
        assert len(arrived) == 1 and asked == []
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
        new.fill("a long new passphrase")
        repeat.fill("a long new passphrase!")
        assert repeat.evaluate("field => field.validationMessage") != ""
        page.get_by_role("button", name="Change password").click()
        # The browser refuses the field, which takes the cursor: the dialog
        # that would ask the proof stays closed.
        expect(repeat).to_be_focused()
        expect(page.locator("dialog#change-password")).to_be_hidden()
        repeat.fill("a long new passphrase")
        assert repeat.evaluate("field => field.validationMessage") == ""
        assert violations(page) == []


def test_an_entry_taken_out_of_a_grant_asks_before_the_page_is_left(
    page: Page, settings: Settings, services: Services
) -> None:
    """The bin leaves no field that differs, and the grant would reach
    every folder once saved."""
    grant = Grant(accounts=["*"], allow=["mail.read"], folders=["inbox"])
    services.roles.create_role(ADMIN, "reader", [grant])
    asked = _asked(page)
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        for removes in (False, True):
            page.goto(f"{base}/ui/roles/reader")
            page.eval_on_selector_all(
                "main details", "all => all.map(d => d.open = true)"
            )
            page.click('button[data-toggle="grant-0"]')
            if removes:
                page.get_by_role("button", name="Remove inbox").click()
            page.click('a[href="/ui/log"]')
            page.wait_for_url(f"{base}/ui/log")
            assert asked == (["beforeunload"] if removes else [])


def test_a_double_click_makes_one_token(
    page: Page, settings: Settings, services: Services
) -> None:
    user = services.users.create_user(ADMIN, "bot", [], [])
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        posts: list[str] = []
        page.on(
            "request", lambda r: posts.append(r.url) if r.method == "POST" else None
        )
        page.goto(f"{base}/ui/users/{user.id}?tab=access")
        page.fill("#f-token-name", "laptop")
        page.locator("#new-token button.primary").dblclick()
        expect(page.locator("code.secret")).to_be_visible()
        assert len(posts) == 1
        assert violations(page) == []
    assert len(services.tokens.list_tokens(ADMIN, user.id)) == 1
