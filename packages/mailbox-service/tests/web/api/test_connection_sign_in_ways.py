"""A connected app makes no way to sign in and removes none, also for a
user with users.manage: no API token, no password, no second factor gone.
Through an API token of the same user they answer as before."""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from benethos_mailbox_service.domain.users.rules import SIGN_IN_WAYS

from ...conftest import ADMIN
from .connect_helpers import Connected

REFUSED = "a connected app cannot make or remove a way to sign in"
# Refused as well: test_connection_webhooks.py.
WEBHOOK_CHANGES = ("create_webhook", "update_webhook", "renew_webhook_secret")


class Managers:
    """A user with users.manage, its connection and an API token, and
    another user it manages."""

    def __init__(self) -> None:
        self.connected = Connected()
        services = self.connected.services
        manager = services.users.create_user(
            ADMIN, "manager", [], [], service=["users.manage"], ui_sign_in=True
        )
        services.auth.passwords.keep(manager.id, "hashed", must_change=False)
        self.manager_id = manager.id
        self.connected.user_id = manager.id
        self.connection = self.connected.bearer()
        plain = services.auth.issue_token(manager.id, "tests").plain
        self.api_token = {"Authorization": f"Bearer {plain}"}
        other = services.users.create_user(ADMIN, "other", [], [], ui_sign_in=True)
        services.auth.passwords.keep(other.id, "hashed", must_change=False)
        self.other_id = other.id

    def calls(self, user_id: str) -> list[tuple[str, str, dict[str, str] | None]]:
        return [
            ("POST", f"/v1/users/{user_id}/tokens", {"name": "made"}),
            # Without a password the service makes a one-time one.
            ("POST", f"/v1/users/{user_id}/password", {}),
            ("DELETE", f"/v1/users/{user_id}/second-factor", None),
            ("DELETE", f"/v1/users/{user_id}/second-factor/totp/dev_1", None),
            ("DELETE", f"/v1/users/{user_id}/second-factor/passkeys/pk_1", None),
        ]

    def call(
        self,
        method: str,
        path: str,
        body: Mapping[str, object] | None,
        header: dict[str, str],
    ) -> tuple[int, str]:
        answer = self.connected.client.request(method, path, json=body, headers=header)
        message = answer.json()["error"]["message"] if answer.status_code >= 400 else ""
        return answer.status_code, message


@pytest.fixture
def managers() -> Managers:
    return Managers()


def test_a_connection_makes_and_removes_no_way_to_sign_in(managers: Managers) -> None:
    services = managers.connected.services
    tokens_before = services.tokens.list_tokens(ADMIN, managers.other_id)
    password_before = services.auth.passwords.stored(managers.other_id)
    for method, path, body in managers.calls(managers.other_id):
        assert managers.call(method, path, body, managers.connection) == (403, REFUSED)
    assert services.tokens.list_tokens(ADMIN, managers.other_id) == tokens_before
    assert services.auth.passwords.stored(managers.other_id) == password_before


def test_the_document_names_every_operation_a_connection_is_refused(
    managers: Managers,
) -> None:
    """A client written against it reads why it is answered 403."""
    document = managers.connected.client.app.openapi()  # type: ignore[attr-defined]
    said = {
        operation["operationId"]: " ".join(operation.get("description", "").split())
        for item in document["paths"].values()
        for operation in item.values()
    }
    refused = {*SIGN_IN_WAYS, "update_user", *WEBHOOK_CHANGES}
    unsaid = {name for name in refused if "connected app" not in said[name]}
    assert unsaid == set()


def test_a_connection_makes_no_token_for_its_own_user(managers: Managers) -> None:
    path = f"/v1/users/{managers.manager_id}/tokens"
    answer = managers.call("POST", path, {"name": "mine"}, managers.connection)
    assert answer == (403, REFUSED)
    names = [
        t.name
        for t in managers.connected.services.tokens.list_tokens(
            ADMIN, managers.manager_id
        )
    ]
    assert names == ["tests"]


def test_an_api_token_of_the_same_user_answers_as_before(managers: Managers) -> None:
    answers = [
        managers.call(method, path, body, managers.api_token)[0]
        for method, path, body in managers.calls(managers.other_id)
    ]
    # A token made, a password set, and the user has no second factor.
    assert answers == [201, 200, 404, 404, 404]


def test_a_connection_still_lists_and_revokes_tokens(managers: Managers) -> None:
    services = managers.connected.services
    made = services.auth.issue_token(managers.other_id, "theirs").token
    header = managers.connection
    client = managers.connected.client
    listed = client.get(f"/v1/users/{managers.other_id}/tokens", headers=header)
    assert listed.status_code == 200
    gone = client.delete(
        f"/v1/users/{managers.other_id}/tokens/{made.id}", headers=header
    )
    assert gone.status_code == 204


def test_a_connection_switches_no_ui_sign_in_off(managers: Managers) -> None:
    """It deletes the password and the second factor."""
    path = f"/v1/users/{managers.other_id}"
    passwords = managers.connected.services.auth.passwords
    before = passwords.stored(managers.other_id)
    off: dict[str, object] = {"ui_sign_in": False}
    assert managers.call("PATCH", path, off, managers.connection) == (403, REFUSED)
    assert passwords.stored(managers.other_id) == before
    # Every other change goes through, and so does disabling.
    named: dict[str, object] = {"description": "From the app", "disabled": True}
    assert managers.call("PATCH", path, named, managers.connection)[0] == 200
    assert managers.call("PATCH", path, off, managers.api_token)[0] == 200
    assert passwords.stored(managers.other_id) is None
    # Off already, it is no change.
    assert managers.call("PATCH", path, off, managers.connection)[0] == 200
