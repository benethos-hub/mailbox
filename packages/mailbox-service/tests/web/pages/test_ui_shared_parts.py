"""The parts every page shares (docs/mailbox-service/ui/look.md 7): the
notices, the words that stand in several places."""

from __future__ import annotations

from fastapi.testclient import TestClient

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
    assert '<span class="tag">default</span>' in settings
    # What waits for the person is amber.
    assert '<span class="tag warn" data-changed-mark hidden>changed' in settings
    # A single right is blue as a group is, in the font of a name.
    role = post(
        ui,
        "/ui/roles",
        {"id": "senders", "grants": "1", "g0_allow": "send", "g0_more": "list_folders"},
    )
    assert '<span class="tag accent">send</span>' in role.text
    assert '<span class="tag accent mono">list_folders</span>' in role.text


def test_the_primary_comes_first_with_cancel_beside_it(ui: TestClient) -> None:
    page = ui.get("/ui/password").text
    assert 'Change password</button><a class="btn" href="/ui">Cancel</a>' in page
