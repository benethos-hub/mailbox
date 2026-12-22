"""An error at its field: the field is framed, the text stands under it
and the cursor goes there, and the notice on top points to it (UI 4.7)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.providers.memory import MemoryProvider
from benethos_mailbox_service.errors import ProviderAuthError

from ...ui_helpers import post

pytestmark = pytest.mark.usefixtures("master_key")

LONG = "a long new passphrase"


def _control(page: str, name: str) -> str:
    """The tag of the control named ``name``."""
    found = re.search(rf'<(?:input|select)[^>]*name="{re.escape(name)}"[^>]*>', page)
    assert found, f"no control {name} on the page"
    return found[0]


def _marked(page: str) -> list[str]:
    """The ids of the fields the page marks."""
    return re.findall(r'aria-invalid="true" aria-describedby="e-([\w.-]+)[ "]', page)


def _notices(page: str) -> list[str]:
    return re.findall(r'<div class="notice err" role="alert">(.*?)</div>', page)


def _said_at(page: str, where: str) -> str:
    found = re.search(
        rf'<span class="field-error" id="e-{where}"[^>]*>(.*?)</span>', page
    )
    assert found, f"nothing said at {where}"
    return found[1]


def _password(ui: TestClient, current: str, new: str, repeat: str) -> str:
    fields = {
        "current_password": current,
        "new_password": new,
        "repeat_password": repeat,
    }
    return post(ui, "/ui/password", fields).text


def test_a_wrong_password_starts_at_the_new_one_again(ui: TestClient) -> None:
    """The new password is never sent back, so the dialog of the proof
    would stand over two empty fields: it stays closed, the refusal
    stands at the top and the cursor in New password."""
    page = _password(ui, "not the one", LONG, LONG)
    assert "data-open" not in page
    [notice] = _notices(page)
    assert notice == "Your password is not right."
    assert "autofocus" in _control(page, "new_password")
    assert "autofocus" not in _control(page, "current_password")
    assert _marked(page) == []
    assert "The field is marked below." not in page


def test_two_new_passwords_that_differ_mark_the_repeat(ui: TestClient) -> None:
    page = _password(ui, "not the one", LONG, LONG + "!")
    assert _marked(page) == ["repeat"]
    assert "autofocus" in _control(page, "repeat_password")
    assert "autofocus" not in _control(page, "current_password")
    assert "data-open" not in page


def test_a_page_without_an_error_marks_nothing(ui: TestClient) -> None:
    page = ui.get("/ui/password").text
    assert _marked(page) == []
    assert "field-error" not in page
    assert "autofocus" in _control(page, "new_password")
    assert "autofocus" not in _control(page, "current_password")
    assert "The field is marked below." not in page


def _refuse_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    async def refused(self: MemoryProvider) -> None:
        raise ProviderAuthError("login failed")

    monkeypatch.setattr(MemoryProvider, "verify", refused)


def test_a_refused_connect_marks_the_password(
    ui: TestClient, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    services.vault.initialize()
    _refuse_sign_in(monkeypatch)
    page = post(
        ui,
        "/ui/accounts",
        {
            "email": "c@example.org",
            "provider": "memory",
            "host": "imap.example.org",
            "password": "secret-pw",
        },
    ).text
    [where] = _marked(page)
    assert where.startswith("password")
    assert "login failed" in _said_at(page, where)
    assert "autofocus" in _control(page, "password")


def test_a_refused_secret_marks_its_field_on_the_account(
    ui: TestClient,
    client: TestClient,
    services: Services,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    services.vault.initialize()
    created = client.post(
        "/v1/accounts",
        json={
            "provider": "memory",
            "email": "c@example.org",
            "settings": {"host": "imap.example.org"},
        },
    ).json()
    url = f"/ui/accounts/{created['id']}"
    _refuse_sign_in(monkeypatch)
    page = post(ui, url, {"display_name": "Kept", "password": "secret-pw"}).text
    assert _marked(page) == ["password"]
    assert "autofocus" in _control(page, "password")
    assert "secret-pw" not in page
    # A refusal without a secret typed marks no field.
    plain = post(ui, url, {"display_name": "Kept", "port": "0"}).text
    assert 'class="notice err"' in plain
    assert _marked(plain) == []


def test_a_refused_setting_is_marked_at_its_control(ui: TestClient) -> None:
    page = ui.get("/ui/settings").text
    was = re.search(r'name="was\.session_idle_hours" value="([^"]*)"', page)
    assert was
    data = {
        "held": ["session_idle_hours"],
        "step": "review",
        "was.session_idle_hours": was[1],
        "s.session_idle_hours": "soon",
    }
    refused = post(ui, "/ui/settings", data).text
    assert _marked(refused) == ["s-session_idle_hours"]
    assert "soon is no number" in _said_at(refused, "s-session_idle_hours")
    assert 'class="setting-field invalid"' in refused
    # The other settings stay unmarked.
    assert "aria-invalid" not in _control(refused, "s.log_level")


@pytest.mark.parametrize("typed", ["inf", "Infinity", "1e400", "nan"])
def test_a_number_that_is_not_finite_is_refused_at_its_field(
    ui: TestClient, services: Services, typed: str
) -> None:
    page = ui.get("/ui/settings").text
    was = re.search(r'name="was\.webhook_timeout" value="([^"]*)"', page)
    assert was
    data = {
        "held": ["webhook_timeout"],
        "step": "review",
        "was.webhook_timeout": was[1],
        "s.webhook_timeout": typed,
    }
    refused = post(ui, "/ui/settings", data)
    assert refused.status_code == 400
    assert _marked(refused.text) == ["s-webhook_timeout"]
    assert f"{typed} is no number" in _said_at(refused.text, "s-webhook_timeout")
    assert services.settings.live.current().webhook_timeout == float(was[1])
