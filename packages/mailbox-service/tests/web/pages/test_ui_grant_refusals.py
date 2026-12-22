"""A refused form of rights opens the row the refusal belongs to, alone,
marks its field and counts the rows as the editor shows them (UI 4.7)."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant

from ...conftest import ADMIN
from ...ui_helpers import post


def _open_rows(page: str) -> list[str]:
    return re.findall(r'class="row-form open" id="grant-([a-z0-9]+)"', page)


def _marked(page: str) -> list[str]:
    return re.findall(r'aria-invalid="true" aria-describedby="e-([\w-]+)"', page)


def _two_grants(second: dict[str, str]) -> dict[str, object]:
    fields: dict[str, object] = {
        "name": "anna",
        "grants": "2",
        "g0_accounts": "*",
        "g0_allow": "mail.read",
        "g1_accounts": "*",
        "g1_allow": "mail.read",
    }
    fields.update({f"g1_{key}": value for key, value in second.items()})
    return fields


def test_a_refused_grant_opens_its_row_alone_and_marks_the_field(
    ui: TestClient,
) -> None:
    page = post(ui, "/ui/users", _two_grants({"max": "soon"})).text
    assert "Grant 2: sends per day must be a number." in page
    assert _open_rows(page) == ["1"]
    assert _marked(page) == ["g1_max"]
    assert 'id="e-g1_max"' in page
    # The limits of that row unfold, so the field is in view.
    row = page.split('id="grant-1"')[1].split('id="grant-new"')[0]
    assert '<details class="fold" open>' in row


def test_a_date_refused_marks_valid_until(ui: TestClient) -> None:
    page = post(ui, "/ui/users", _two_grants({"expires": "someday"})).text
    assert _marked(page) == ["g1_expires"]
    assert _open_rows(page) == ["1"]


def test_the_number_counts_the_rows_as_shown(ui: TestClient) -> None:
    fields = _two_grants({"max": "soon"})
    fields.update(
        {"grants": "3", "g2_accounts": "*", "g2_allow": "mail.read", "g0_remove": "1"}
    )
    page = post(ui, "/ui/users", fields).text
    # The removed first grant is not shown again: the refused one is the first.
    assert "Grant 1: sends per day must be a number." in page
    assert _marked(page) == ["g0_max"]
    assert _open_rows(page) == ["0"]


def test_a_role_opens_its_refused_row(ui: TestClient) -> None:
    post(
        ui,
        "/ui/roles",
        {"id": "reader", "grants": "1", "g0_accounts": "*", "g0_allow": "mail.read"},
    )
    page = post(
        ui,
        "/ui/roles/reader",
        {
            "grants": "2",
            "g0_accounts": "*",
            "g0_allow": "mail.read",
            "g1_accounts": "*",
            "g1_allow": "mail.read",
            "g1_recipients": "nobody",
        },
    ).text
    assert "Grant 2: nobody is not an address" in page
    assert _open_rows(page) == ["1"]
    assert _marked(page) == ["g1_recipients"]


def test_a_refusal_of_no_row_opens_the_rows_as_before(ui: TestClient) -> None:
    fields = _two_grants({})
    fields["name"] = ""
    page = post(ui, "/ui/users", fields).text
    assert 'class="notice err"' in page
    assert _marked(page) == ["name"]
    assert _open_rows(page) == ["0", "1", "new"]


def test_a_stored_grant_that_sends_to_nobody_is_not_widened_by_a_save(
    ui: TestClient, services: Services
) -> None:
    """The page as it is, saved untouched and with another field changed."""
    stored = Grant(accounts=["*"], allow=["send"], recipients=[])
    user = services.users.create_user(ADMIN, "bot", [], [])
    users = services.repositories.users
    users.save(user.model_copy(update={"grants": [stored]}))
    page = ui.get(f"/ui/users/{user.id}?tab=rights").text
    assert "sending to</span> nobody" in page
    assert 'name="g0_nobody" value="1" checked' in page
    form = {
        "grants": "1",
        "g0_accounts": "*",
        "g0_allow": "send",
        "g0_nobody": "1",
        "signs_in_to": "api",
    }
    post(ui, f"/ui/users/{user.id}", {**form, "disabled": "1"})
    saved = users.get(user.id)
    assert (saved.grants, saved.disabled) == ([stored], True)
    # Unticked, it is a choice: to anyone.
    del form["g0_nobody"]
    post(ui, f"/ui/users/{user.id}", form)
    assert users.get(user.id).grants[0].recipients is None
