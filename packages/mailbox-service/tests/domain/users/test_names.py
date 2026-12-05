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


def test_a_name_stored_before_with_a_control_character_stays_usable(
    client: TestClient, services: Services
) -> None:
    services.users._users.save(User(id="usr_old", name=f"old{chr(0x14)}name"))

    listed = client.get("/v1/users").json()["items"]

    assert "usr_old" in [u["id"] for u in listed]
    assert client.delete("/v1/users/usr_old").status_code == 204
