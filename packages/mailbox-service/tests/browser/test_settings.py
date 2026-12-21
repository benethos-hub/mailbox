"""The settings page in a browser: changes counted and marked in the
page, a folded group with its count, Open all and Fold all that keep
what was typed, Save in view at the head and one dialog with the
password once, a refused value kept, Discard, Reset in the page, the
question before the page is left, its groups that fold with a turning
chevron, a search by the keyboard, the kinds of account ticked, and a
Google client set in its dialog, whose step waits while the form holds
a change."""

from __future__ import annotations

import re

from playwright.sync_api import Dialog, Locator, Page, expect

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.activity import HOST

from ..conftest import CHEAP, browser_admin
from .conftest import apart, served, sign_in, violations

HOSTS = "connect_redirect_hosts"

# What stands in for a client secret here, never on the page.
NEVER_SHOWN = "never-shown-on-the-page"


def _steps_wait(page: Page) -> None:
    """Beside each locked step of its own, what it waits for."""
    take = page.locator("[data-own-step]").first
    expect(take).to_be_disabled()
    wait = take.locator("xpath=following-sibling::*[@data-own-wait]").first
    expect(wait).to_have_text("Waits for your 2 changes: save or discard them first.")


def test_changes_are_counted_in_the_page_and_saved_once(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    live = services.settings.live
    loopback = live.current().connect_loopback
    hosts = [*live.current().connect_redirect_hosts, "app.example.org"]
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings")
        head = page.locator("[data-save-head]")
        count = page.locator("[data-save-count]")
        expect(head).to_be_hidden()
        connect = page.locator("details#group-connect")
        page.locator("details#group-connect > summary").click()
        page.locator('input[name="s.connect_loopback"]').click()
        expect(head).to_be_visible()
        expect(count).to_have_text("1 change")
        mark = page.locator('[data-setting="connect_loopback"] [data-changed-mark]')
        expect(mark).to_be_visible()
        page.fill(f"#f-s-{HOSTS}-new", "app.example.org")
        page.keyboard.press("Enter")
        expect(count).to_have_text("2 changes")
        _steps_wait(page)
        # Folded, the group counts its changes.
        page.locator("details#group-connect > summary").click()
        expect(connect).not_to_have_attribute("open", "")
        expect(connect.locator("[data-group-count]")).to_have_text("2 changed")
        # Open all and Fold all act in the page and keep what was typed.
        page.click("[data-open-all]")
        expect(page.locator("details#group-sign_in")).to_have_attribute("open", "")
        assert page.url == f"{base}/ui/settings"
        page.fill('input[name="s.session_idle_hours"]', "0.5")
        expect(count).to_have_text("3 changes")
        page.click("[data-fold-all]")
        expect(connect).not_to_have_attribute("open", "")
        page.click("[data-open-all]")
        expect(page.locator('input[name="s.session_idle_hours"]')).to_have_value("0.5")
        # Save stays in view at the end of the page.
        page.locator("details.card").last.scroll_into_view_if_needed()
        save = page.locator('button[form="settings-form"]')
        expect(save).to_be_in_viewport()
        save.click()
        dialog = page.locator("dialog#save-settings")
        expect(dialog).to_be_visible()
        expect(dialog).to_contain_text("Save 3 changes?")
        expect(dialog).to_contain_text("app.example.org")
        page.fill("#f-save-settings-password", password)
        dialog.locator('button[value="save"]').click()
        expect(page.get_by_text("3 settings changed.")).to_be_visible()
        expect(head).to_be_hidden()
        now = live.current()
        assert now.connect_loopback is not loopback
        assert now.session_idle_hours == 0.5
        assert now.connect_redirect_hosts == hosts
        assert violations(page) == []


def test_a_number_is_compared_as_a_number(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/settings?open=sign_in")
        field = page.locator('input[name="s.session_idle_hours"]')
        head = page.locator("[data-save-head]")
        expect(field).to_have_value("8")
        field.fill("8.0")
        expect(head).to_be_hidden()
        field.fill("9")
        expect(page.locator("[data-save-count]")).to_have_text("1 change")
        field.fill(" 8 ")
        expect(head).to_be_hidden()
        assert violations(page) == []


def test_the_kinds_of_account_are_ticked_and_saved(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    live = services.settings.live
    live.take_once()
    live.set("providers", ["jmap"], HOST)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings?open=accounts")
        setting = page.locator('[data-setting="providers"]')
        head = page.locator("[data-save-head]")
        expect(setting.get_by_label("JMAP")).to_be_checked()
        setting.get_by_label("IMAP").check()
        expect(page.locator("[data-save-count]")).to_have_text("1 change")
        setting.get_by_label("IMAP").uncheck()
        expect(head).to_be_hidden()
        # Reset ticks the default, which is none.
        setting.locator("[data-reset]").click()
        expect(setting.locator("[data-tick]:checked")).to_have_count(0)
        setting.get_by_label("POP3").check()
        page.click('button[form="settings-form"]')
        page.fill("#f-save-settings-password", password)
        page.locator('dialog#save-settings button[value="save"]').click()
        expect(page.get_by_text("1 setting changed.")).to_be_visible()
        assert live.current().providers == ["pop3"]
        assert violations(page) == []


def test_a_refused_value_stays_and_discard_drops_it(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    asked: list[str] = []

    def answer(dialog: Dialog) -> None:
        asked.append(dialog.type)
        dialog.accept()

    page.on("dialog", answer)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings?open=sign_in")
        idle = page.locator('input[name="s.session_idle_hours"]')
        idle.fill("soon")
        page.click('button[form="settings-form"]')
        expect(page.get_by_text("soon is no number")).to_be_visible()
        expect(idle).to_have_value("soon")
        # The cursor stands in the field refused (UI.md 4.7).
        expect(idle).to_be_focused()
        expect(idle).to_have_attribute("aria-invalid", "true")
        expect(page.locator("[data-save-count]")).to_have_text("1 change")
        expect(page.locator("dialog#save-settings")).to_have_count(0)
        page.click("form[data-discard] button")
        expect(page.locator("dialog#confirm")).to_be_visible()
        page.click("#confirm-ok")
        expect(page.locator("[data-save-head]")).to_be_hidden()
        page.locator("details#group-sign_in > summary").click()
        expect(idle).to_have_value("8")
        assert asked == []
        # Leaving the page with a change asks first.
        idle.fill("2")
        page.click('a[href="/ui/log"]')
        page.wait_for_url(f"{base}/ui/log")
        assert asked == ["beforeunload"]
        assert services.settings.live.current().session_idle_hours == 8
        assert violations(page) == []


def test_reset_sets_the_default_in_the_page_and_a_change_takes_it_back(
    page: Page, settings: Settings, services: Services
) -> None:
    name, password = apart(browser_admin, services)
    live = services.settings.live
    live.take_once()
    live.set("rate_limit_per_minute", 600, HOST)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings?open=requests")
        setting = page.locator('[data-setting="rate_limit_per_minute"]')
        field = setting.locator("[data-value]")
        tick = setting.locator("[data-reset-tick]")
        expect(setting.locator("[data-reset-plain]")).to_be_hidden()
        expect(field).to_have_value("600")
        setting.locator("[data-reset]").click()
        default = setting.get_attribute("data-default")
        expect(field).to_have_value(default or "")
        expect(tick).to_be_checked()
        expect(setting.locator("[data-changed-mark]")).to_be_visible()
        field.fill("7")
        expect(tick).not_to_be_checked()
        setting.locator("[data-reset]").click()
        page.click('button[form="settings-form"]')
        dialog = page.locator("dialog#save-settings")
        expect(dialog).to_contain_text("its default")
        page.fill("#f-save-settings-password", password)
        dialog.locator('button[value="save"]').click()
        expect(page.get_by_text("1 setting changed.")).to_be_visible()
        assert live.current().rate_limit_per_minute == live.start.rate_limit_per_minute
        assert violations(page) == []


# How the chevron of a group is turned.
_TURN = (
    "id => getComputedStyle(document.querySelector(`#${id} > summary`),"
    " '::before').transform"
)


def _turn(page: Page, group: str) -> str:
    turned: str = page.evaluate(_TURN, f"group-{group}")
    return turned


def _turned(page: Page, group: str, away_from: str) -> None:
    """Waits until the chevron of ``group`` is turned from ``away_from``."""
    page.wait_for_function(
        f"([id, was]) => ({_TURN})(id) !== was", arg=[f"group-{group}", away_from]
    )


def test_the_groups_fold_and_a_search_by_the_keyboard(
    page: Page, settings: Settings, services: Services
) -> None:
    with served(settings, services) as base:
        sign_in(page, base, *apart(browser_admin, services))
        page.goto(f"{base}/ui/settings")
        retention = page.locator("details#group-retention")
        summary = page.locator("details#group-retention > summary")
        summary.focus()
        folded = _turn(page, "retention")
        page.keyboard.press("Enter")
        expect(retention).to_have_attribute("open", "")
        # The chevron turns from right to down, and back.
        _turned(page, "retention", folded)
        opened = _turn(page, "retention")
        page.keyboard.press("Enter")
        expect(retention).not_to_have_attribute("open", "")
        _turned(page, "retention", opened)
        # Open all and Fold all act in the page.
        page.click("[data-open-all]")
        expect(page.locator("details.card[open]")).to_have_count(9)
        assert page.url == f"{base}/ui/settings"
        page.click("[data-fold-all]")
        expect(page.locator("details.card[open]")).to_have_count(0)
        # The search narrows in the page, Enter loads nothing.
        page.fill('input[name="q"]', "audit record")
        page.keyboard.press("Enter")
        expect(retention).to_have_attribute("open", "")
        expect(retention.get_by_text("Days an audit record is kept")).to_be_visible()
        expect(page.locator("details.card").filter(visible=True)).to_have_count(1)
        assert page.url == f"{base}/ui/settings"
        assert violations(page) == []


def test_a_google_client_set_in_its_dialog_and_its_secret_never_shown(
    page: Page, master_key: None
) -> None:
    settings = Settings(storage="memory")
    services = build_services(settings, password_hasher=CHEAP)
    services.vault.initialize()
    services.settings.live.take_once()
    name, password = apart(browser_admin, services)
    with served(settings, services) as base:
        sign_in(page, base, name, password)
        page.goto(f"{base}/ui/settings?open=accounts")
        page.click('button[data-dialog="app-google"]')
        dialog = page.locator("dialog#app-google")
        expect(dialog).to_be_visible()
        page.fill("#f-app-google-client", "client.example.org")
        page.fill("#f-app-google-secret", NEVER_SHOWN)
        page.fill("#f-app-google-password", password)
        dialog.locator('button[type="submit"]').click()
        expect(page.get_by_text("App changed.")).to_be_visible()
        group = page.locator("details#group-accounts")
        expect(group).to_have_attribute("open", "")
        expect(group).to_contain_text("client.example.org")
        secret = group.locator(
            "xpath=.//dt[normalize-space()='Google client']/following-sibling::dd[1]"
            "//dt[normalize-space()='Client secret']/following-sibling::dd[1]"
        )
        expect(secret).to_have_text(re.compile(r"^\s*set\b"))
        # Opened again, the secret's field is empty.
        page.click('button[data-dialog="app-google"]')
        expect(page.locator("#f-app-google-secret")).to_have_value("")
        expect(page.locator("#f-app-google-client")).to_have_value("client.example.org")
        page.locator("dialog#app-google [data-close]").click()
        # A step of its own waits while the form holds a change.
        steps = page.locator('button[data-dialog="app-google"]')
        expect(steps).to_be_enabled()
        page.locator('input[name="s.discovery_ispdb"]').click()
        expect(steps).to_be_disabled()
        # A locked button looks locked, and pointing at it changes nothing.
        locked = steps.first
        assert _look(locked)[:2] == ("0.5", "not-allowed")
        before = _look(locked)
        locked.hover(force=True)
        assert _look(locked) == before
        assert NEVER_SHOWN not in page.content()
        assert violations(page) == []


def _look(button: Locator) -> tuple[str, str, str]:
    """The opacity, the cursor and the background a button shows."""
    found: list[str] = button.evaluate(
        "b => { const s = getComputedStyle(b);"
        " return [s.opacity, s.cursor, s.backgroundColor]; }"
    )
    return found[0], found[1], found[2]
