"""The proof is asked in one shape: in the page's dialog, opened by the
step's button, with the sentence ``confirm_fields`` writes itself, and a
dialog's button repeats the word of the one that opened it. The address
lists save in two steps: Save lists each change in a dialog that asks
the proof once (docs/mailbox-service/ui/pages.md 4.7)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.domain.rights import Access

from ...conftest import ADMIN, UI_PASSWORD
from ...ui_helpers import post

pytestmark = pytest.mark.usefixtures("master_key")

SHARED = "https://files.example.org/shared/"
OTHER = "https://other.example.org/files/"
SAID = ("Your password confirms it is you.", "Your password and a second step")


def _outside_dialogs(page: str) -> str:
    return re.sub(r"<dialog\b.*?</dialog>", "", page, flags=re.S)


def _dialogs_asking(page: str) -> list[str]:
    dialogs = re.findall(r"<dialog\b.*?</dialog>", page, flags=re.S)
    return [d for d in dialogs if 'name="password"' in d]


def _asks_in_dialogs_alone(page: str) -> None:
    assert 'name="password"' not in _outside_dialogs(page)
    asking = _dialogs_asking(page)
    assert asking
    for dialog in asking:
        assert any(said in dialog for said in SAID), dialog[:120]
        assert "Enter your password" not in dialog


def _review(ui: TestClient, path: str, urls: list[str], **more: str) -> str:
    return post(ui, path, {"attach_urls": urls, "step": "review", **more}).text


def _admin_id(services: Services) -> str:
    [admin] = [u for u in services.users.list_users(ADMIN) if u.name == "admin"]
    return admin.id


def test_the_five_places_ask_in_a_dialog(ui: TestClient, services: Services) -> None:
    services.vault.initialize()
    for path in ("/ui/second-factor", "/ui/recovery-key", "/ui/settings"):
        _asks_in_dialogs_alone(ui.get(path).text)
    own = ui.get(f"/ui/users/{_admin_id(services)}?tab=settings").text
    assert 'name="password"' not in own
    _asks_in_dialogs_alone(_review(ui, "/ui/attach-urls", [SHARED]))
    user = services.users.create_user(ADMIN, "files", [], [])
    page = ui.get(f"/ui/users/{user.id}").text
    assert 'name="password"' not in _outside_dialogs(page)
    _asks_in_dialogs_alone(_review(ui, f"/ui/users/{user.id}/attach-urls", [SHARED]))


def test_settings_says_save_where_it_said_confirm(ui: TestClient) -> None:
    page = ui.get("/ui/settings").text
    was = re.search(r'name="was\.session_idle_hours" value="([^"]*)"', page)
    assert was
    data = {
        "held": ["session_idle_hours"],
        "step": "review",
        "was.session_idle_hours": was[1],
        "s.session_idle_hours": "0.5",
    }
    review = post(ui, "/ui/settings", data).text
    [dialog] = re.findall(r'<dialog[^>]*id="save-settings".*?</dialog>', review, re.S)
    assert re.search(r'value="save">.*?Save</button>', dialog)
    assert "Confirm</button>" not in dialog


def test_save_lists_each_change_and_saves_after_the_proof(
    ui: TestClient, services: Services
) -> None:
    services.repositories.users.save(
        services.repositories.users.get(_admin_id(services)).model_copy(
            update={"attach_urls": [SHARED]}
        )
    )
    path = "/ui/attach-urls"
    shown = _review(ui, path, [OTHER])
    [dialog] = re.findall(r'<dialog[^>]*id="save-urls".*?</dialog>', shown, re.S)
    assert "data-open" in dialog and "Save 2 changes?" in dialog
    assert f'Adds <span class="mono">{OTHER}</span>' in dialog
    assert f'Takes out <span class="mono">{SHARED}</span>' in dialog
    assert services.users.own_user(_access(services)).attach_urls == [SHARED]
    # A wrong password opens the dialog again, with the list kept.
    wrong = post(
        ui, path, {"attach_urls": [OTHER], "step": "save", "password": "wrong"}
    ).text
    assert re.search(r'<dialog[^>]*id="save-urls"[^>]*data-open', wrong)
    assert 'name="attach_urls" value="' + OTHER + '"' in wrong
    proof = {"step": "save", "password": UI_PASSWORD}
    saved = post(ui, path, {"attach_urls": [OTHER], **proof}).text
    assert "Saved. 1 kept." in saved
    # A list as it was opens no dialog, and a refused one neither.
    assert "Nothing changed." in _review(ui, path, [OTHER])
    refused = _review(ui, path, ["http://files.example.org/"])
    assert 'class="notice err"' in refused and "save-urls" not in refused


def _access(services: Services) -> Access:
    access = services.auth.access_of(_admin_id(services))
    assert access is not None
    return access
