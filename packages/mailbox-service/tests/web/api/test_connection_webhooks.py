"""A connected app makes no webhook and changes none: a webhook belongs to
its user and would go on posting after the connection ended. It lists
them and removes one."""

from __future__ import annotations

from benethos_mailbox_service.data.models import Grant

from ...conftest import ADMIN
from .connect_helpers import Connected

HOOK = {"url": "https://hooks.example.org/mail"}
REFUSED = "a connected app cannot make or change a webhook"


def test_a_connection_makes_and_changes_no_webhook(master_key: None) -> None:
    connected = Connected()
    services = connected.services
    services.vault.initialize()
    owner = services.users.create_user(
        ADMIN,
        "owner",
        [],
        [Grant(accounts=["*"], allow=["mail.read"])],
        service=["webhooks.manage"],
        ui_sign_in=True,
    )
    services.auth.passwords.keep(owner.id, "hashed", must_change=False)
    connected.user_id = owner.id
    through = connected.bearer()
    plain = services.auth.issue_token(owner.id, "tests").plain
    token = {"Authorization": f"Bearer {plain}"}
    client = connected.client
    made = client.post("/v1/webhooks", json=HOOK, headers=token)
    assert made.status_code == 201
    path = f"/v1/webhooks/{made.json()['id']}"
    other = {"url": "https://elsewhere.example.org/"}
    for method, where, body in [
        ("POST", "/v1/webhooks", HOOK),
        ("PATCH", path, other),
        ("POST", f"{path}/secret", None),
    ]:
        answer = client.request(method, where, json=body, headers=through)
        assert answer.status_code == 403, where
        assert answer.json()["error"]["message"] == REFUSED
    [listed] = client.get("/v1/webhooks", headers=through).json()
    assert listed["url"] == HOOK["url"]
    assert client.delete(path, headers=through).status_code == 204
