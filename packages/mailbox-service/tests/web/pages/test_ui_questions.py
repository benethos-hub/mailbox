"""What a page asks before it acts, and what it does not offer where it
knows the answer (docs/mailbox-service/ui/look.md, the question before a
form)."""

from __future__ import annotations

import asyncio
import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Folder, Grant

from ...conftest import ADMIN


def _form_to(page: str, action: str) -> str:
    found = re.search(rf'<form [^>]*action="{re.escape(action)}"[^>]*>', page)
    assert found, f"no form to {action}"
    return found[0]


def test_a_one_time_password_asks_while_the_user_has_a_password(
    ui: TestClient, services: Services
) -> None:
    user = services.users.create_user(ADMIN, "anna", [], [], ui_sign_in=True)
    action = f"/ui/users/{user.id}/one-time"
    first = _form_to(ui.get(f"/ui/users/{user.id}?tab=access").text, action)
    assert "data-confirm" not in first
    asyncio.run(
        services.auth.passwords.set(
            user.id, "anna", "a long passphrase", must_change=True
        )
    )
    again = _form_to(ui.get(f"/ui/users/{user.id}?tab=access").text, action)
    assert "data-confirm=\"Replace this user's password?" in again
    assert 'data-confirm-label="Make a one-time password"' in again


def test_a_role_some_user_holds_names_them_in_place_of_delete(
    ui: TestClient, services: Services, account_id: str
) -> None:
    grant = Grant(accounts=[account_id], allow=["mail.read"])
    services.roles.create_role(ADMIN, "mail readers", [grant])
    delete = 'action="/ui/roles/mail%20readers/delete"'
    assert delete in ui.get("/ui/roles/mail%20readers").text
    for name in ("guest", "host"):
        services.users.create_user(ADMIN, name, ["mail readers"], [])
    page = ui.get("/ui/roles/mail%20readers").text
    assert delete not in page
    assert "Held by guest, host. Take the role from them first." in page
    assert 'href="/ui/users?role=mail%20readers"' in page


def test_a_folder_that_holds_something_says_so_in_place_of_the_bin(
    ui: TestClient, services: Services, account_id: str
) -> None:
    adapter = services.adapters.get(account_id)
    adapter.folders.append(Folder(id="full", name="Full", total=12))
    adapter.folders.append(Folder(id="outer", name="Outer", total=0))
    adapter.folders.append(Folder(id="outer/a", name="A", parent_id="outer", total=0))
    here = f"/ui/accounts/{account_id}/mail"
    full = ui.get(here, params={"folder": "full"}).text
    assert "Holds 12 messages. Only an empty folder can be deleted." in full
    assert 'aria-label="Delete Full"' not in full
    outer = ui.get(here, params={"folder": "outer"}).text
    assert "Holds folders. Only an empty folder can be deleted." in outer
    assert 'aria-label="Delete Outer"' not in outer
    empty = ui.get(here, params={"folder": "outer/a"}).text
    assert 'aria-label="Delete A"' in empty
    assert "Only an empty folder can be deleted.</p>" not in empty
    # One line under the folders says where a folder is changed.
    assert "Open a folder to rename, move or delete it." in empty


def test_send_asks_only_once_a_recipient_is_typed(
    ui: TestClient, account_id: str
) -> None:
    filled = 'data-confirm-when="filled:f-to f-cc f-bcc"'
    assert filled in ui.get(f"/ui/accounts/{account_id}/compose").text
    # An empty To of a reply is its original's sender: Send asks.
    reply = ui.get(
        f"/ui/accounts/{account_id}/compose",
        params={"original": "m1", "action": "reply"},
    ).text
    assert 'value="send" data-confirm=' in reply and filled not in reply
