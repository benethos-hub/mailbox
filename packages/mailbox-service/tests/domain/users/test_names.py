"""The name of a user, a role or a token: one line, without a control
character, and one name however its letters are written. A name stored
before keeps its characters."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import User

from ...conftest import ADMIN

WORDS = ("correct horse battery staple", "another passphrase of words")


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


@pytest.mark.usefixtures("master_key")
@pytest.mark.parametrize("surrogate", ["\\ud800", "\\udc00"])
def test_an_account_or_a_webhook_with_a_lone_surrogate_is_refused(
    client: TestClient, services: Services, account_id: str, surrogate: str
) -> None:
    """Stored, it would break the list of accounts for everyone, the list
    of webhooks for its owner. A password is no text with half of a
    character either."""
    services.vault.initialize()
    new_user = {"name": "Anna", "ui_sign_in": True}
    user = client.post("/v1/users", json=new_user).json()
    hook = client.post(
        "/v1/webhooks", json={"url": "https://hooks.example.org/mail"}
    ).json()
    text = f'"x{surrogate}y"'
    new = '{"provider": "memory", "email": "new@example.org", '
    before = client.get(f"/v1/accounts/{account_id}").json()

    def sent(method: str, path: str, body: str) -> int:
        return client.request(
            method, path, content=body, headers={"Content-Type": "application/json"}
        ).status_code

    for held in (
        f'"settings": {{"note": {text}}}',
        f'"settings": {{{text}: "x"}}',
        f'"credentials": {{"password": {text}}}',
        f'"credentials": {{{text}: "x"}}',
    ):
        assert sent("POST", "/v1/accounts", f"{new}{held}}}") == 400, held
        assert sent("PATCH", f"/v1/accounts/{account_id}", f"{{{held}}}") == 400, held
    url = '"url": "https://hooks.example.org/new"'
    assert [
        sent("POST", "/v1/webhooks", f'{{{url}, "accounts": [{text}]}}'),
        sent("PATCH", f"/v1/webhooks/{hook['id']}", f'{{"accounts": [{text}]}}'),
        sent(
            "POST",
            f"/v1/users/{user['id']}/password",
            f'{{"password": "a long passphrase {surrogate}"}}',
        ),
    ] == [400] * 3
    assert client.get(f"/v1/accounts/{account_id}").json() == before
    assert len(client.get("/v1/accounts").json()["items"]) == 1
    assert [h["id"] for h in client.get("/v1/webhooks").json()] == [hook["id"]]


def test_a_nul_in_a_setting_is_refused_and_an_old_one_can_go(
    client: TestClient, services: Services, account_id: str
) -> None:
    """What 0.19.0 stored under such a name is still removed with null."""
    path = f"/v1/accounts/{account_id}"
    refused = client.patch(path, json={"settings": {"note": "a\x00b"}})
    assert refused.status_code == 400
    assert refused.json()["error"]["message"] == (
        "the setting note holds a NUL or half of a character"
    )
    # Several lines are no harm in a value.
    kept = client.patch(path, json={"settings": {"note": "a\nb"}})
    assert kept.json()["settings"]["note"] == "a\nb"
    held = services.repositories.accounts
    held.update(held.get(account_id), {**held.settings(account_id), "a\nb": "x"})
    removed = client.patch(path, json={"settings": {"a\nb": None}})
    assert removed.status_code == 200
    assert "a\nb" not in removed.json()["settings"]


@pytest.mark.parametrize("role_id", ["team/a", ".", "..", "new"])
def test_a_role_id_stays_a_path_segment(client: TestClient, role_id: str) -> None:
    """The id stands in the path of the role's own routes and pages."""
    made = client.post("/v1/roles", json={"id": role_id, "grants": []})

    assert made.status_code == 400, made.text
    assert role_id not in [r["id"] for r in client.get("/v1/roles").json()]
    assert client.post("/v1/roles", json={"id": "reader.2", "grants": []}).is_success


# The flag of Scotland, a word of Mongolian, a soft hyphen of a web page.
@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("\U0001f3f4\U000e0067\U000e0062", "U+E0067 at character 2"),
        ("\u182d\u180e\u1820", "U+180E at character 2"),
        ("Post\u00adfach", "U+00AD at character 5"),
    ],
)
def test_every_refusal_names_the_character_and_its_place(
    client: TestClient, account_id: str, name: str, found: str
) -> None:
    user = f"/v1/users/{client.post('/v1/users', json={'name': 'script'}).json()['id']}"
    for method, path, body in [
        ("POST", "/v1/users", {"name": name}),
        ("PATCH", user, {"description": name}),
        ("POST", f"{user}/tokens", {"name": name}),
        ("PATCH", f"/v1/accounts/{account_id}", {"display_name": name}),
    ]:
        answer = client.request(method, path, json=body)
        assert answer.status_code == 400, path
        said = answer.json()["error"]["message"]
        assert said.endswith(f"or an invisible mark: {found}"), path


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Rene\u0301", "Ren\u00e9"),
        ("Anna\u00a0Schmidt", "anna schmidt"),
        ("\uff21nna", "Anna"),
    ],
)
def test_two_spellings_of_one_name_are_one_user(
    client: TestClient, one: str, other: str
) -> None:
    assert client.post("/v1/users", json={"name": one}).status_code == 201
    again = client.post("/v1/users", json={"name": other})
    assert again.status_code == 409


def test_a_name_is_kept_composed(client: TestClient) -> None:
    made = client.post("/v1/users", json={"name": "Rene\u0301"})
    assert made.json()["name"] == "Ren\u00e9"


async def test_a_name_stored_decomposed_signs_in_as_it_is_typed(
    services: Services,
) -> None:
    services.users.create_user(ADMIN, "admin", [], [], ui_sign_in=True)
    for number, name in enumerate(("Rene\u0301", "Ren\u00e9")):
        user = User(id=f"usr_{number}", name=name, ui_sign_in=True)
        services.repositories.users.save(user)
        await services.auth.passwords.set(
            user.id, name, WORDS[number], must_change=False
        )
    # Two stored before such names counted as one: each by its own spelling.
    one = await services.auth.sign_in("rene\u0301", WORDS[0], source="10.0.0.1")
    two = await services.auth.sign_in("ren\u00e9", WORDS[1], source="10.0.0.1")
    assert (one.user_id, two.user_id) == ("usr_0", "usr_1")
    services.repositories.users.delete("usr_1")
    typed = await services.auth.sign_in("ren\u00e9", WORDS[0], source="10.0.0.1")
    assert typed.user_id == "usr_0"


def test_a_name_stored_before_with_a_control_character_stays_usable(
    client: TestClient, services: Services
) -> None:
    services.users._users.save(User(id="usr_old", name=f"old{chr(0x14)}name"))

    listed = client.get("/v1/users").json()["items"]

    assert "usr_old" in [u["id"] for u in listed]
    assert client.delete("/v1/users/usr_old").status_code == 204
