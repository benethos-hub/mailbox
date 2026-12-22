"""The name of a user, a role or a token: one line, without a control
character. A name stored before keeps its characters."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import User


@pytest.mark.parametrize("code", [0x14, 0x0A, 0x94, 0x9B], ids=hex)
def test_a_name_with_a_line_break_or_a_control_character_is_refused(
    client: TestClient, code: int
) -> None:
    name = f"in{chr(code)}side"
    user = client.post("/v1/users", json={"name": "script"}).json()

    made = client.post("/v1/users", json={"name": name})
    role = client.post("/v1/roles", json={"id": name, "grants": []})
    token = client.post(f"/v1/users/{user['id']}/tokens", json={"name": name})
    renamed = client.patch(f"/v1/users/{user['id']}", json={"name": name})

    assert [made.status_code, role.status_code, token.status_code] == [400] * 3
    assert renamed.status_code == 400
    assert "control character" in renamed.json()["error"]["message"]
    assert client.get(f"/v1/users/{user['id']}").json()["name"] == "script"


@pytest.mark.parametrize("surrogate", ["\\ud800", "\\udc00"])
def test_a_name_with_a_lone_surrogate_is_refused(
    client: TestClient, account_id: str, surrogate: str
) -> None:
    """JSON can carry a lone surrogate, which no store can write: it is a
    refusal of the name, never a failure of the service."""
    user = client.post("/v1/users", json={"name": "script"}).json()
    name = f'"in{surrogate}side"'

    def sent(method: str, path: str, body: str) -> int:
        return client.request(
            method, path, content=body, headers={"Content-Type": "application/json"}
        ).status_code

    assert [
        sent("POST", "/v1/users", f'{{"name": {name}}}'),
        sent("POST", "/v1/roles", f'{{"id": {name}, "grants": []}}'),
        sent("POST", f"/v1/users/{user['id']}/tokens", f'{{"name": {name}}}'),
        sent("PATCH", f"/v1/users/{user['id']}", f'{{"name": {name}}}'),
        sent("PATCH", f"/v1/accounts/{account_id}", f'{{"display_name": {name}}}'),
    ] == [400] * 5
    assert client.get("/v1/users").status_code == 200
    assert client.get("/v1/roles").status_code == 200


@pytest.mark.parametrize("surrogate", ["\\ud800", "\\udc00"])
def test_an_account_id_or_a_role_with_a_lone_surrogate_is_refused(
    client: TestClient, surrogate: str
) -> None:
    """Stored, it would break the list of users or roles for everyone."""
    user = client.post("/v1/users", json={"name": "script"}).json()
    grants = f'[{{"accounts": ["x{surrogate}y"], "allow": ["mail.read"]}}]'

    def sent(method: str, path: str, body: str) -> int:
        return client.request(
            method, path, content=body, headers={"Content-Type": "application/json"}
        ).status_code

    assert [
        sent("POST", "/v1/users", f'{{"name": "a", "grants": {grants}}}'),
        sent("PATCH", f"/v1/users/{user['id']}", f'{{"grants": {grants}}}'),
        sent("POST", "/v1/roles", f'{{"id": "r", "grants": {grants}}}'),
        sent("POST", "/v1/users", f'{{"name": "b", "roles": ["r{surrogate}"]}}'),
        sent("PATCH", f"/v1/users/{user['id']}", f'{{"roles": ["r{surrogate}"]}}'),
        sent(
            "POST",
            "/v1/accounts",
            f'{{"provider": "memory", "email": "a{surrogate}@example.org"}}',
        ),
    ] == [422, 422, 422, 400, 400, 400]
    assert client.get("/v1/users").status_code == 200
    assert client.get("/v1/roles").status_code == 200
    assert client.get(f"/v1/users/{user['id']}").status_code == 200


@pytest.mark.parametrize("role_id", ["team/a", ".", "..", "new"])
def test_a_role_id_stays_a_path_segment(client: TestClient, role_id: str) -> None:
    """The id stands in the path of the role's own routes and pages."""
    made = client.post("/v1/roles", json={"id": role_id, "grants": []})

    assert made.status_code == 400, made.text
    assert role_id not in [r["id"] for r in client.get("/v1/roles").json()]
    assert client.post("/v1/roles", json={"id": "reader.2", "grants": []}).is_success


def test_a_name_stored_before_with_a_control_character_stays_usable(
    client: TestClient, services: Services
) -> None:
    services.users._users.save(User(id="usr_old", name=f"old{chr(0x14)}name"))

    listed = client.get("/v1/users").json()["items"]

    assert "usr_old" in [u["id"] for u in listed]
    assert client.delete("/v1/users/usr_old").status_code == 204
