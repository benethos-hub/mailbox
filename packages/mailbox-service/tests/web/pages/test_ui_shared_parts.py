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
