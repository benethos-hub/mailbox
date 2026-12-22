"""The parts every page shares (docs/mailbox-service/ui/look.md 7): the
notices, the words that stand in several places."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services

from ...conftest import ADMIN
from ...ui_helpers import post


def test_the_message_after_a_form_is_green_and_a_remark_neutral(
    ui: TestClient,
) -> None:
    made = post(ui, "/ui/roles", {"id": "readers", "grants": "0"})
    assert (
        '<div class="notice ok" role="status">Role readers created.</div>' in made.text
    )
    assert '<div class="notice ok"' not in ui.get("/ui/roles").text


def test_blue_is_a_right_and_a_fact_has_a_grey_outline(ui: TestClient) -> None:
    users = ui.get("/ui/users").text
    assert '<span class="tag">you</span>' in users
    settings = ui.get("/ui/settings").text
    assert '<span class="tag accent' not in settings
    assert (
        '<span class="tag" '
        'title="Not set anywhere: the value of the service">default</span>'
    ) in settings
    # What waits for the person is amber.
    assert '<span class="tag warn" data-changed-mark hidden>changed' in settings
    # A single right is blue as a group is, in the font of a name.
    role = post(
        ui,
        "/ui/roles",
        {"id": "senders", "grants": "1", "g0_allow": "send", "g0_more": "list_folders"},
    )
    assert (
        '<span class="tag accent" title="send mail and see its outbox">send</span>'
        in role.text
    )
    assert '<span class="tag accent mono">list_folders</span>' in role.text


def test_the_primary_comes_first_with_cancel_beside_it(ui: TestClient) -> None:
    page = ui.get("/ui/password").text
    assert 'Change password</button><a class="btn" href="/ui">Cancel</a>' in page


def test_an_empty_list_offers_its_first_step_and_no_bar(ui: TestClient) -> None:
    page = ui.get("/ui/webhooks").text
    assert '<div class="empty">No webhook yet.<div class="empty-action">' in page
    assert page.count('href="/ui/webhooks/new"') == 2
    assert 'role="search"' not in page
    # With a filter the bar stays, so the filter can be taken back.
    filtered = ui.get("/ui/webhooks?failing=1").text
    assert 'role="search"' in filtered
    assert "No webhook matches." in filtered
    assert "> Failing</label>" in filtered


def test_an_empty_token_list_has_no_column_heads(
    ui: TestClient, services: Services
) -> None:
    user = services.users.create_user(ADMIN, "anna", [], [])
    page = ui.get(f"/ui/users/{user.id}?tab=access").text
    tokens = page.split("<h2>Tokens</h2>")[1].split("</section>")[0]
    assert "No token yet." in tokens
    assert "<thead>" not in tokens


URL_FIELD = (
    'autocapitalize="none" spellcheck="false" autocomplete="off" inputmode="url"'
)


def test_a_list_of_addresses_takes_the_keyboard_of_an_address(
    ui: TestClient, services: Services
) -> None:
    rule = "Each is https, or http for this computer alone"
    [admin] = [u for u in services.users.list_users(ADMIN) if u.name == "admin"]
    own = ui.get(f"/ui/users/{admin.id}?tab=settings").text
    user = services.users.create_user(ADMIN, "anna", [], [])
    others = ui.get(f"/ui/users/{user.id}?tab=settings").text
    for page in (own, others):
        block = page[page.index('placeholder="New address"') :].split("</form>")[0]
        assert (
            f'placeholder="New address" aria-label="New address" {URL_FIELD}' in block
        )
        assert f'<span class="hint">{rule}' in block
    settings = ui.get("/ui/settings").text
    hosts = settings.split('data-setting="connect_redirect_hosts"')[1]
    assert URL_FIELD in hosts.split('data-setting="')[0]


def _icon_of(page: str, start: str) -> str:
    """The icon of the control that begins with ``start``."""
    found = re.search(
        re.escape(start) + r'[^>]*>\s*<svg[^>]*><use href="[^"#]*#([\w-]+)"', page
    )
    assert found, start
    return found[1]


def test_two_controls_side_by_side_never_share_an_icon(
    ui: TestClient, account_id: str
) -> None:
    form = ui.get(f"/ui/accounts/{account_id}/compose").text
    send = _icon_of(
        form, '<button class="primary" type="submit" name="do" value="send"'
    )
    queue = _icon_of(form, '<button type="submit" name="do" value="queue"')
    assert (send, queue) == ("send", "hourglass-split")
    mail = ui.get(f"/ui/accounts/{account_id}/mail").text
    heads = {
        word: _icon_of(mail, f'href="/ui/accounts/{account_id}/{path}"')
        for word, path in (
            ("Outbox", "outbox"),
            ("Drafts", "drafts"),
            ("Write", "compose"),
        )
    }
    assert heads == {
        "Outbox": "hourglass-split",
        "Drafts": "file-earmark-text",
        "Write": "pencil-square",
    }
