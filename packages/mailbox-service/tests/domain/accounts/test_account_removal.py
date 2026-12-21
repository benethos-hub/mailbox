"""An account removed leaves no id behind in the grants of users and
roles: a grant loses it, a grant without an account left goes, ``*``
stays."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant, ProviderType
from benethos_mailbox_service.errors import StorageError

from ...conftest import ADMIN, create_account


def _remove(services: Services, account_id: str) -> None:
    asyncio.run(services.accounts.delete(ADMIN, account_id))


def _two(services: Services) -> tuple[str, str]:
    gone = create_account(services.accounts, ProviderType.MEMORY, "a@example.com")
    kept = create_account(services.accounts, ProviderType.MEMORY, "b@example.com")
    return gone.id, kept.id


def _activities(services: Services) -> list[str]:
    return [r.activity for r in services.audit.list_activity(ADMIN, limit=100).items]


def _added(services: Services, before: int) -> list[str]:
    """The activities kept since ``before`` were, the newest first."""
    found = _activities(services)
    return found[: len(found) - before]


def test_a_grant_on_the_removed_account_alone_goes(services: Services) -> None:
    gone, kept = _two(services)
    anna = services.users.create_user(
        ADMIN, "Anna", [], [Grant(accounts=[gone], allow=["accounts.manage"])]
    )
    _remove(services, gone)
    assert services.users.get_user(ADMIN, anna.id).grants == []


def test_a_grant_on_two_accounts_keeps_the_other_with_all_it_holds(
    services: Services,
) -> None:
    gone, kept = _two(services)
    grant = Grant(
        accounts=[gone, kept],
        allow=["mail.read", "send"],
        recipients=["*@example.org"],
        max_sends_per_day=5,
    )
    anna = services.users.create_user(ADMIN, "Anna", [], [grant])
    _remove(services, gone)
    [left] = services.users.get_user(ADMIN, anna.id).grants
    assert left == grant.model_copy(update={"accounts": [kept]})


def test_a_grant_on_every_account_stays(services: Services) -> None:
    gone, _ = _two(services)
    every = Grant(accounts=["*"], allow=["mail.read"])
    anna = services.users.create_user(ADMIN, "Anna", [], [every])
    before = len(_activities(services))
    _remove(services, gone)
    assert services.users.get_user(ADMIN, anna.id).grants == [every]
    # Not saved, so no line of its own: only the removal's.
    assert _added(services, before) == ["accounts.removed"]


def test_a_grant_of_a_role_without_an_account_stays(services: Services) -> None:
    gone, _ = _two(services)
    named = Grant(accounts=[gone], allow=["mail.read"])
    none = Grant(accounts=[], allow=["send"], recipients=["*@example.org"])
    services.roles.create_role(ADMIN, "mixed", [named, none])
    _remove(services, gone)
    assert services.roles.get_role(ADMIN, "mixed").grants == [none]


def test_a_role_loses_the_account_as_a_user_does(services: Services) -> None:
    gone, kept = _two(services)
    alone = Grant(accounts=[gone], allow=["mail.read"])
    both = Grant(accounts=[gone, kept], allow=["mail.write"])
    every = Grant(accounts=["*"], allow=["mail.read"])
    services.roles.create_role(ADMIN, "readers", [alone, both, every])
    _remove(services, gone)
    assert services.roles.get_role(ADMIN, "readers").grants == [
        both.model_copy(update={"accounts": [kept]}),
        every,
    ]


def test_the_audit_holds_a_line_per_user_and_role_changed(services: Services) -> None:
    gone, _ = _two(services)
    grant = Grant(accounts=[gone], allow=["mail.read"])
    services.users.create_user(ADMIN, "Anna", [], [grant])
    services.users.create_user(ADMIN, "Bert", [], [grant])
    services.users.create_user(ADMIN, "Cleo", [], [])
    services.roles.create_role(ADMIN, "readers", [grant])
    before = len(_activities(services))
    _remove(services, gone)
    assert sorted(_added(services, before)) == sorted(
        ["users.changed", "users.changed", "users.role_replaced", "accounts.removed"]
    )


def test_a_removal_that_fails_leaves_the_grants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from benethos_mailbox_service.assembly import build_services
    from benethos_mailbox_service.config import Settings

    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(tmp_path))
    services = build_services(Settings(storage="sqlite"))
    try:
        gone, _ = _two(services)
        grant = Grant(accounts=[gone], allow=["mail.read"])
        anna = services.users.create_user(ADMIN, "Anna", [], [grant])
        services.roles.create_role(ADMIN, "readers", [grant])

        def full(*_: object) -> None:
            raise StorageError("the disk is full")

        monkeypatch.setattr(services.repositories.roles, "save", full)
        with pytest.raises(StorageError):
            _remove(services, gone)
        assert services.users.get_user(ADMIN, anna.id).grants == [grant]
        assert gone in {a.id for a in services.accounts.list(ADMIN)}
    finally:
        services.close()


def test_the_api_no_longer_names_the_account(
    client: TestClient, services: Services
) -> None:
    gone, kept = _two(services)
    anna = services.users.create_user(
        ADMIN, "Anna", [], [Grant(accounts=[gone, kept], allow=["mail.read"])]
    )
    assert client.delete(f"/v1/accounts/{gone}").status_code == 204
    answer = client.get(f"/v1/users/{anna.id}")
    assert answer.status_code == 200, answer.text
    assert gone not in answer.text
    assert answer.json()["grants"][0]["accounts"] == [kept]
