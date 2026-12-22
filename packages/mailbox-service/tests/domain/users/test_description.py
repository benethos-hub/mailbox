"""A user's description: one line, trimmed, at most ``MAX_DESCRIPTION``
characters, an empty text none, a refusal that names the rule and never
the text. Made with the user, changed with the right to change it, and
named by the audit as changed, never with its text."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.domain.users import MAX_DESCRIPTION, described
from benethos_mailbox_service.errors import BadRequestError, ForbiddenError

from ...conftest import ADMIN


def test_a_description_is_kept_without_the_spaces_around_it() -> None:
    assert described("  Reads the night shift's mail \t") == (
        "Reads the night shift's mail"
    )


@pytest.mark.parametrize("empty", ["", "   ", "\t"])
def test_an_empty_text_is_none(empty: str) -> None:
    assert described(empty) is None


def test_the_length_is_counted_after_the_trim() -> None:
    longest = "x" * MAX_DESCRIPTION
    assert described(f"  {longest}  ") == longest


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("y" * (MAX_DESCRIPTION + 1), f"has {MAX_DESCRIPTION} characters at most"),
        ("first line\nsecond line", "must not hold a line break"),
        ("a bell\x07rings", "control character"),
        ("a C1\x85char", "control character"),
    ],
)
def test_a_description_that_breaks_a_rule_is_refused(text: str, rule: str) -> None:
    with pytest.raises(BadRequestError) as refused:
        described(text)
    assert rule in refused.value.message
    assert text.strip()[:10] not in refused.value.message


TEXT = "Reads the mail of the night shift"


def test_a_user_is_made_with_a_description_or_none(services: Services) -> None:
    made = services.users.create_user(ADMIN, "night", [], [], description=f" {TEXT} ")
    assert made.description == TEXT
    plain = services.users.create_user(ADMIN, "day", [], [], description="  ")
    assert plain.description is None
    with pytest.raises(BadRequestError):
        services.users.create_user(ADMIN, "broken", [], [], description="a\nb")
    assert [user.name for user in services.users.list_users(ADMIN)] == [
        "night",
        "day",
    ]


def test_a_change_sets_leaves_and_takes_away_the_description(
    services: Services,
) -> None:
    user = services.users.create_user(ADMIN, "night", [], [])
    changed = services.users.update_user(ADMIN, user.id, description=TEXT)
    assert changed.description == TEXT
    # None leaves it, also beside another change.
    renamed = services.users.update_user(ADMIN, user.id, name="nights")
    assert renamed.description == TEXT
    # An empty text takes it away.
    gone = services.users.update_user(ADMIN, user.id, description="")
    assert gone.description is None
    assert services.users.get_user(ADMIN, user.id).description is None


def test_the_audit_names_the_change_and_never_the_text(services: Services) -> None:
    user = services.users.create_user(ADMIN, "night", [], [], description=TEXT)
    services.users.update_user(ADMIN, user.id, description=TEXT + " too")
    rows = services.audit.list_activity(ADMIN, limit=10).items
    said = [row.model_dump_json() for row in rows]
    assert any("changed user" in one and "description" in one for one in said)
    assert not [one for one in said if "night shift" in one]


def test_the_same_description_again_is_no_change(services: Services) -> None:
    user = services.users.create_user(ADMIN, "night", [], [], description=TEXT)
    before = len(services.audit.list_activity(ADMIN, limit=50).items)
    services.users.update_user(ADMIN, user.id, description=f"{TEXT}  ")
    assert len(services.audit.list_activity(ADMIN, limit=50).items) == before


def test_a_description_is_changed_by_the_right_to_change_the_user(
    services: Services,
) -> None:
    user = services.users.create_user(ADMIN, "night", [], [])
    reader = services.users.create_user(ADMIN, "reader", [], [], service=["users.read"])
    access = services.auth.access_of(reader.id)
    assert access is not None
    with pytest.raises(ForbiddenError):
        services.users.update_user(access, user.id, description=TEXT)
    with pytest.raises(ForbiddenError):
        services.users.update_user(access, reader.id, description=TEXT)


def test_the_list_finds_a_user_by_a_word_of_its_description(
    services: Services,
) -> None:
    services.users.create_user(ADMIN, "night", [], [], description=TEXT)
    services.users.create_user(ADMIN, "day", [], [], description="Billing")
    services.users.create_user(ADMIN, "shiftless", [], [])

    def found(wanted: str) -> list[str]:
        return [u.name for u in services.users.list_users(ADMIN, name=wanted)]

    assert found("NIGHT SHIFT") == ["night"]
    assert found("shift") == ["night", "shiftless"]
    assert found("bill") == ["day"]
    # Name and description are never read as one text.
    assert found("night reads") == []


def test_the_api_makes_reads_changes_and_takes_away_a_description(
    client: TestClient,
) -> None:
    made = client.post("/v1/users", json={"name": "night", "description": TEXT})
    assert made.status_code == 201, made.text
    assert made.json()["description"] == TEXT
    path = f"/v1/users/{made.json()['id']}"
    assert client.get(path).json()["description"] == TEXT
    # Missing or null leaves it.
    assert client.patch(path, json={"name": "nights"}).json()["description"] == TEXT
    left = client.patch(path, json={"description": None})
    assert left.json()["description"] == TEXT
    changed = client.patch(path, json={"description": "  Billing  "})
    assert changed.json()["description"] == "Billing"
    gone = client.patch(path, json={"description": ""})
    assert gone.status_code == 200 and gone.json()["description"] is None
    plain = client.post("/v1/users", json={"name": "day"})
    assert plain.json()["description"] is None
    found = client.get("/v1/users", params={"name": "nights"}).json()["items"]
    assert [user["name"] for user in found] == ["nights"]


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("z" * (MAX_DESCRIPTION + 1), "characters at most"),
        ("one\ntwo", "line break"),
        ("bell\x07", "control character"),
    ],
)
def test_the_api_refuses_a_description_that_breaks_a_rule(
    client: TestClient, text: str, rule: str
) -> None:
    refused = client.post("/v1/users", json={"name": "night", "description": text})
    assert refused.status_code == 400
    assert rule in refused.json()["error"]["message"]
    user = client.post("/v1/users", json={"name": "day"}).json()
    changed = client.patch(f"/v1/users/{user['id']}", json={"description": text})
    assert changed.status_code == 400
    assert rule in changed.json()["error"]["message"]


def test_me_reads_the_own_description(client: TestClient, services: Services) -> None:
    me = client.get("/v1/me").json()
    assert me["description"] is None
    services.users.update_user(ADMIN, me["user_id"], description=TEXT)
    assert client.get("/v1/me").json()["description"] == TEXT


def test_the_api_documents_the_description(client: TestClient) -> None:
    schemas = client.app.openapi()["components"]["schemas"]  # type: ignore[attr-defined]
    for schema in ("UserCreate", "UserUpdate", "UserInfo", "Me"):
        assert "description" in schemas[schema]["properties"], schema
    params = client.app.openapi()["paths"]["/v1/users"]["get"]["parameters"]  # type: ignore[attr-defined]
    [name] = [param for param in params if param["name"] == "name"]
    assert "description" in name["description"]
