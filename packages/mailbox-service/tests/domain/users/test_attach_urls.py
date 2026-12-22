"""A user's own addresses the MCP server may fetch a file to attach from:
kept with the user, read through the API and changed by none of its
routes, saved as a whole after the proof of whoever saves it, a list as
it was without one, each held to the rules the MCP server compares a
URL by."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.domain.activity import HOST
from benethos_mailbox_service.domain.auth import Proof
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.errors import BadRequestError, ForbiddenError

from ...conftest import ADMIN, UI_PASSWORD, browser_admin, browser_user

SHARED = "https://files.example.org/shared/"
LOCAL = "http://127.0.0.1:8080/v1/links/"
OTHER = "https://other.example.org/files/"


def _access(services: Services, name: str) -> Access:
    user = services.auth.user_named(name)
    assert user is not None
    access = services.auth.access_of(user.id)
    assert access is not None
    return access


def _admin(services: Services) -> Access:
    name, _ = browser_admin(services)
    return _access(services, name)


def _kept(services: Services, user_id: str, urls: list[str]) -> None:
    """The user's list stored as it is, without a proof, for a test of
    what is read."""
    user = services.repositories.users.get(user_id)
    services.repositories.users.save(user.model_copy(update={"attach_urls": urls}))


def test_the_api_reads_the_list_and_changes_it_nowhere(
    client: TestClient, services: Services
) -> None:
    made = client.post("/v1/users", json={"name": "files", "attach_urls": [LOCAL]})
    assert made.status_code == 201
    assert made.json()["attach_urls"] == []
    path = f"/v1/users/{made.json()['id']}"
    _kept(services, made.json()["id"], [SHARED])
    assert client.get(path).json()["attach_urls"] == [SHARED]
    changed = client.patch(path, json={"attach_urls": [], "name": "renamed"})
    assert changed.status_code == 200
    assert changed.json()["attach_urls"] == [SHARED]
    assert client.get(path).json()["attach_urls"] == [SHARED]


def test_the_api_documents_the_list_as_read_alone(client: TestClient) -> None:
    schemas = client.app.openapi()["components"]["schemas"]  # type: ignore[attr-defined]
    assert "attach_urls" not in schemas["UserCreate"]["properties"]
    assert "attach_urls" not in schemas["UserUpdate"]["properties"]
    assert "attach_urls" in schemas["UserInfo"]["properties"]


def test_an_address_kept_before_a_rule_is_left_out_of_what_a_caller_may_use(
    services: Services,
) -> None:
    user = services.users.create_user(ADMIN, "files", [], [])
    broken = "https://files.example.org:0/a/"
    _kept(services, user.id, [broken, SHARED])
    access = services.auth.access_of(user.id)
    assert access is not None
    assert services.attach_urls.of_caller(access) == [SHARED]
    # The list itself shows it, to be taken out.
    assert services.users.get_user(ADMIN, user.id).attach_urls == [broken, SHARED]


def _proof(password: str = UI_PASSWORD) -> Proof:
    return Proof(password)


def test_an_administrator_saves_a_list_with_its_own_password(
    services: Services,
) -> None:
    admin = _admin(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    urls = [SHARED, "", LOCAL, f" {SHARED} "]
    saved = asyncio.run(services.attach_urls.set_for(admin, user.id, urls, _proof()))
    # Once each, in their order, without the spaces around them or an
    # empty field.
    assert (saved.urls, saved.changed) == ([SHARED, LOCAL], True)
    assert services.users.get_user(ADMIN, user.id).attach_urls == [SHARED, LOCAL]
    newest = services.audit.list_activity(ADMIN, limit=1).items[0]
    said = newest.model_dump_json()
    assert "changed user" in said and "attach_urls" in said
    assert "127.0.0.1" not in said and "files.example.org" not in said
    assert newest.user_id == admin.user_id
    # Several changes at once: one taken out, one added, one save.
    again = asyncio.run(
        services.attach_urls.set_for(admin, user.id, [LOCAL, OTHER], _proof())
    )
    assert again.urls == [LOCAL, OTHER]


def test_a_list_as_it_was_asks_nothing_and_saves_nothing(
    services: Services,
) -> None:
    admin = _admin(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    _kept(services, user.id, [SHARED])
    before = services.audit.list_activity(ADMIN, limit=1).items[0].id
    for proof in (Proof(), _proof("not the password")):
        saved = asyncio.run(
            services.attach_urls.set_for(admin, user.id, [f" {SHARED}", ""], proof)
        )
        assert (saved.urls, saved.changed) == ([SHARED], False)
    # No change recorded, no wrong password counted.
    assert services.audit.list_activity(ADMIN, limit=1).items[0].id == before


def test_a_wrong_or_missing_password_saves_nothing(services: Services) -> None:
    admin = _admin(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    _kept(services, user.id, [LOCAL])
    for password in ("", "not the password"):
        with pytest.raises(BadRequestError, match="the password is not right"):
            asyncio.run(
                services.attach_urls.set_for(
                    admin, user.id, [LOCAL, SHARED], _proof(password)
                )
            )
    assert services.users.get_user(ADMIN, user.id).attach_urls == [LOCAL]


def test_a_refused_address_names_the_rule_before_the_password_is_asked(
    services: Services,
) -> None:
    admin = _admin(services)
    user = services.users.create_user(ADMIN, "files", [], [])
    for value, rule in [
        ("http://files.example.org/hidden-part/", "http only for 127.0.0.1"),
        ("https://files.example.org/hidden-part/?q=1", "has no query"),
        ("https://who@files.example.org/hidden-part/", "names no user"),
    ]:
        with pytest.raises(BadRequestError) as refused:
            asyncio.run(
                services.attach_urls.set_for(
                    admin, user.id, [SHARED, value], _proof("not the password")
                )
            )
        message = str(refused.value)
        assert "attach_urls" in message and rule in message
        assert "hidden" not in message
    assert services.users.get_user(ADMIN, user.id).attach_urls == []
    # No refusal above counted as a wrong password.
    asyncio.run(services.attach_urls.set_for(admin, user.id, [SHARED], _proof()))


def test_a_list_has_a_length_and_so_has_an_address(services: Services) -> None:
    """Refused before the password is asked, on either page."""
    name, _ = browser_user(services, service=["attach.own"])
    holder, admin = _access(services, name), _admin(services)
    many = [f"https://files.example.org/{number}/" for number in range(51)]
    long = "https://files.example.org/".ljust(2001, "a")
    for urls, rule in [(many, "50 addresses at most"), ([long], "2000 characters")]:
        wrong = _proof("not the password")
        for save in (
            services.attach_urls.set_own(holder, urls, wrong),
            services.attach_urls.set_for(admin, holder.user_id, urls, wrong),
        ):
            with pytest.raises(BadRequestError, match=rule):
                asyncio.run(save)
    # One named twice counts once.
    kept = [*many[:50], many[0], long[:2000]][1:]
    asyncio.run(services.attach_urls.set_own(holder, kept[:50], _proof()))
    assert len(services.users.own_user(holder).attach_urls) == 50


def test_only_who_may_update_the_user_saves_its_list(services: Services) -> None:
    name, _ = browser_user(services, service=["attach.own"])
    holder = _access(services, name)
    other = services.users.create_user(ADMIN, "other", [], [])
    with pytest.raises(ForbiddenError, match="update_user"):
        asyncio.run(services.attach_urls.set_for(holder, other.id, [SHARED], _proof()))
    assert services.users.get_user(ADMIN, other.id).attach_urls == []
    # Its own list it saves, with its own password.
    asyncio.run(services.attach_urls.set_own(holder, [SHARED], _proof()))
    assert services.users.get_user(ADMIN, holder.user_id).attach_urls == [SHARED]
    with pytest.raises(BadRequestError, match="the password is not right"):
        asyncio.run(
            services.attach_urls.set_own(holder, [], _proof("not the password"))
        )
    assert services.users.own_user(holder).attach_urls == [SHARED]


def test_without_the_right_no_own_list_is_saved(services: Services) -> None:
    name, _ = browser_user(services)
    plain = _access(services, name)
    with pytest.raises(ForbiddenError, match="set_own_attach_urls"):
        asyncio.run(services.attach_urls.set_own(plain, [SHARED], _proof()))


def _me(client: TestClient, user_id: str) -> list[str]:
    """What /v1/me answers a token of the user, which holds no right."""
    token = client.post(f"/v1/users/{user_id}/tokens", json={"name": "t"}).json()
    answer = client.get("/v1/me", headers={"Authorization": f"Bearer {token['token']}"})
    assert answer.status_code == 200
    urls: list[str] = answer.json()["attach_urls"]
    return urls


def test_me_answers_the_installations_addresses_then_the_users(
    client: TestClient, services: Services
) -> None:
    installation = "https://shared.example.org/files/"
    live = services.settings.live
    live.take_once()
    live.set("attach_urls", [installation, SHARED], HOST)
    made = client.post("/v1/users", json={"name": "caller"}).json()
    _kept(services, made["id"], [LOCAL, SHARED])
    # The installation's first, then the user's, each once.
    assert _me(client, made["id"]) == [installation, SHARED, LOCAL]
    # Every caller is told, the administrator too.
    assert client.get("/v1/me").json()["attach_urls"] == [installation, SHARED]


def test_a_change_shows_at_the_next_call(
    client: TestClient, services: Services
) -> None:
    made = client.post("/v1/users", json={"name": "caller"}).json()
    assert _me(client, made["id"]) == []
    _kept(services, made["id"], [LOCAL])
    assert _me(client, made["id"]) == [LOCAL]
    live = services.settings.live
    live.take_once()
    live.set("attach_urls", [SHARED], HOST)
    assert _me(client, made["id"]) == [SHARED, LOCAL]
    live.set("attach_urls", [], HOST)
    assert _me(client, made["id"]) == [LOCAL]


def test_a_review_names_what_a_save_would_change_and_saves_nothing(
    services: Services,
) -> None:
    name, _ = browser_user(services, service=["attach.own"])
    access = _access(services, name)
    _kept(services, access.user_id, [SHARED, LOCAL])
    review = services.attach_urls.review_own(access, [LOCAL, OTHER, " "])
    assert (review.added, review.removed, review.changed) == ([OTHER], [SHARED], True)
    assert review.urls == [LOCAL, OTHER]
    turned = services.attach_urls.review_own(access, [LOCAL, SHARED])
    assert (turned.added, turned.removed, turned.changed) == ([], [], True)
    same = services.attach_urls.review_own(access, [SHARED, LOCAL])
    assert not same.changed
    with pytest.raises(BadRequestError):
        services.attach_urls.review_own(access, ["http://files.example.org/"])
    assert services.repositories.users.get(access.user_id).attach_urls == [
        SHARED,
        LOCAL,
    ]
    # Another's list only for whoever may update that user.
    admin = _admin(services)
    with pytest.raises(ForbiddenError):
        services.attach_urls.review_for(access, admin.user_id, [OTHER])
    other = services.attach_urls.review_for(admin, access.user_id, [])
    assert other.removed == [SHARED, LOCAL]
