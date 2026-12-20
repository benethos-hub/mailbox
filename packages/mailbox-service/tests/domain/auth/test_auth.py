from __future__ import annotations

import logging
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import (
    ApiToken,
    Grant,
    ProviderType,
    Role,
    User,
)
from benethos_mailbox_service.data.storage import (
    InMemoryPasswordRepository,
    InMemoryRoleRepository,
    InMemoryTokenRepository,
    InMemoryUserRepository,
)
from benethos_mailbox_service.domain.accounts.service import AccountService
from benethos_mailbox_service.domain.auth.passwords import Passwords
from benethos_mailbox_service.domain.auth.service import AuthService
from benethos_mailbox_service.domain.auth.tokens import (
    MAX_TOKEN_DAYS,
    TOKEN_PREFIX,
    hash_token,
    new_token,
)
from benethos_mailbox_service.errors import (
    BadRequestError,
    NotFoundError,
    SetupRequiredError,
    UnauthorizedError,
)

from ...clocks import NOW, Clock
from ...conftest import ADMIN, CHEAP, bearer_for, create_account


def passwords() -> Passwords:
    return Passwords(InMemoryPasswordRepository(), CHEAP)


@pytest.fixture
def repos() -> tuple[
    InMemoryUserRepository, InMemoryRoleRepository, InMemoryTokenRepository
]:
    return InMemoryUserRepository(), InMemoryRoleRepository(), InMemoryTokenRepository()


@pytest.fixture
def service(repos, clock: Clock) -> AuthService:
    users, roles, tokens = repos
    users.save(
        User(
            id="usr_reader",
            name="reader",
            roles=["readers"],
            grants=[Grant(accounts=["acc_a"], allow=["accounts.read"])],
        )
    )
    roles.save(
        Role(id="readers", grants=[Grant(accounts=["acc_a"], allow=["mail.read"])])
    )
    return AuthService(users, roles, tokens, passwords(), clock=clock)


def test_token_format() -> None:
    token = new_token()
    assert token.startswith(TOKEN_PREFIX)
    assert len(token) == len(TOKEN_PREFIX) + 64
    assert token != new_token()


def test_issued_token_authenticates_as_its_user(service: AuthService, repos) -> None:
    issued = service.issue_token("usr_reader", "laptop")
    record, plain = issued.token, issued.plain
    assert record.token_hash == hash_token(plain)
    assert plain not in record.model_dump_json()
    access = service.authenticate(plain)
    assert access.user_id == "usr_reader"
    assert access.allows("list_messages", "acc_a")  # through the role
    assert not access.allows("list_messages", "acc_b")
    assert repos[2].get(record.id).last_used_at == NOW


def test_unknown_token(service: AuthService) -> None:
    with pytest.raises(UnauthorizedError):
        service.authenticate("mbx_nope")


def test_missing_token(service: AuthService) -> None:
    with pytest.raises(UnauthorizedError, match="missing"):
        service.authenticate(None)


def test_revoked_token(service: AuthService) -> None:
    issued = service.issue_token("usr_reader", "laptop")
    record, plain = issued.token, issued.plain
    service.revoke_token(record.id)
    service.revoke_token(record.id)  # idempotent
    with pytest.raises(UnauthorizedError, match="revoked"):
        service.authenticate(plain)


def test_a_revocation_during_an_authentication_stays(
    service: AuthService, repos, monkeypatch: pytest.MonkeyPatch
) -> None:
    issued = service.issue_token("usr_reader", "laptop")
    record, plain = issued.token, issued.plain
    tokens = repos[2]
    found = tokens.find_by_hash

    def revoked_meanwhile(token_hash: str) -> ApiToken | None:
        token = found(token_hash)
        patch.undo()
        service.revoke_token(record.id)  # another request, between the reads
        return token

    with monkeypatch.context() as patch:
        patch.setattr(tokens, "find_by_hash", revoked_meanwhile)
        service.authenticate(plain)
    assert tokens.get(record.id).revoked_at == NOW
    with pytest.raises(UnauthorizedError, match="revoked"):
        service.authenticate(plain)


def test_an_expiry_without_a_time_zone_is_refused(service: AuthService) -> None:
    with pytest.raises(BadRequestError, match="time zone"):
        service.issue_token("usr_reader", "t", expires_at=datetime(2027, 1, 1))


def test_a_token_ends_within_ten_years(service: AuthService) -> None:
    """The API and the UI alike: every token with an end ends by then."""
    last = NOW + timedelta(days=MAX_TOKEN_DAYS)
    assert service.issue_token("usr_reader", "t", expires_at=last).token.expires_at
    with pytest.raises(BadRequestError, match="at most 3650 days"):
        service.issue_token("usr_reader", "t", expires_at=last + timedelta(seconds=1))


def test_expired_token(service: AuthService, clock: Clock) -> None:
    plain = (
        service.issue_token("usr_reader", "t", expires_at=NOW + timedelta(days=1))
    ).plain
    service.authenticate(plain)
    clock.now = NOW + timedelta(days=1)
    with pytest.raises(UnauthorizedError, match="expired"):
        service.authenticate(plain)


def test_disabled_user(service: AuthService, repos) -> None:
    plain = service.issue_token("usr_reader", "t").plain
    users = repos[0]
    users.save(users.get("usr_reader").model_copy(update={"disabled": True}))
    with pytest.raises(UnauthorizedError, match="disabled"):
        service.authenticate(plain)


def test_deleted_user(service: AuthService, repos) -> None:
    plain = service.issue_token("usr_reader", "t").plain
    repos[0].save(User(id="usr_other", name="other"))
    repos[0].delete("usr_reader")
    with pytest.raises(UnauthorizedError):
        service.authenticate(plain)


def test_token_for_unknown_user(service: AuthService) -> None:
    with pytest.raises(NotFoundError):
        service.issue_token("usr_ghost", "t")


def test_nothing_configured_asks_for_setup(repos) -> None:
    with pytest.raises(SetupRequiredError, match="create-admin"):
        AuthService(*repos, passwords()).authenticate("anything")


# --- through the API -------------------------------------------------------


@pytest.fixture
def two_accounts(accounts: AccountService) -> tuple[str, str]:
    a = create_account(accounts, ProviderType.MEMORY, "a@example.com").id
    b = create_account(accounts, ProviderType.MEMORY, "b@example.com").id
    return a, b


def test_list_accounts_shows_only_granted(
    app_client: TestClient, services: Services, two_accounts: tuple[str, str]
) -> None:
    a, _ = two_accounts
    headers = bearer_for(services, Grant(accounts=[a], allow=["accounts.read"]))
    listed = app_client.get("/v1/accounts", headers=headers).json()["items"]
    assert [x["id"] for x in listed] == [a]


def test_foreign_account_is_not_found(
    app_client: TestClient, services: Services, two_accounts: tuple[str, str]
) -> None:
    a, b = two_accounts
    headers = bearer_for(services, Grant(accounts=[a], allow=["accounts.read"]))
    response = app_client.get(f"/v1/accounts/{b}", headers=headers)
    assert response.status_code == 404


def test_missing_right_is_forbidden(
    app_client: TestClient, services: Services, two_accounts: tuple[str, str]
) -> None:
    a, _ = two_accounts
    headers = bearer_for(services, Grant(accounts=[a], allow=["accounts.read"]))
    response = app_client.get(f"/v1/accounts/{a}/messages", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"] == {
        "code": "forbidden",
        "message": f"missing right: list_messages on account {a}",
    }


def test_limited_user_cannot_create_accounts(
    app_client: TestClient, services: Services, two_accounts: tuple[str, str]
) -> None:
    a, _ = two_accounts
    headers = bearer_for(services, Grant(accounts=[a], allow=["accounts.manage"]))
    response = app_client.post(
        "/v1/accounts",
        json={"provider": "memory", "email": "x@example.com"},
        headers=headers,
    )
    assert response.status_code == 403


def test_rights_that_do_not_exist_are_logged_once(
    services: Services, caplog: pytest.LogCaptureFixture
) -> None:
    """Of an older version, say: they give nothing, and the log says so
    once per user, not on every request."""
    from benethos_mailbox_service.data.models import Grant

    anna = services.users.create_user(
        ADMIN, "Anna", [], [Grant(accounts=["*"], allow=["mail.read"])]
    )
    plain = services.tokens.create_token(ADMIN, anna.id, "laptop").plain
    stored = services.repositories.users.get(anna.id)
    old = Grant(accounts=["*"], allow=["mail.read", "mail.teleport"])
    services.repositories.users.save(
        stored.model_copy(update={"grants": [old], "service": ["time.travel"]})
    )
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            access = services.auth.authenticate(plain, source="127.0.0.1")
    assert access.unknown == {"mail.teleport", "time.travel"}
    assert access.allows("list_messages", "acc_x")
    lines = [r for r in caplog.records if "do not exist" in r.getMessage()]
    assert len(lines) == 1
    assert "Anna" in lines[0].getMessage()
    assert "mail.teleport, time.travel" in lines[0].getMessage()


def test_the_use_of_a_token_is_noted_at_most_every_30_seconds(
    service: AuthService, repos, clock: Clock
) -> None:
    issued = service.issue_token("usr_reader", "laptop")
    record, plain = issued.token, issued.plain
    service.authenticate(plain)
    assert repos[2].get(record.id).last_used_at == NOW
    clock.tick(seconds=29)
    service.authenticate(plain)
    assert repos[2].get(record.id).last_used_at == NOW
    clock.tick(seconds=1)
    service.authenticate(plain)
    assert repos[2].get(record.id).last_used_at == NOW + timedelta(seconds=30)


def test_a_use_noted_after_now_is_noted_again(
    service: AuthService, repos, clock: Clock
) -> None:
    issued = service.issue_token("usr_reader", "laptop")
    repos[2].touch(issued.token.id, NOW + timedelta(hours=1))
    service.authenticate(issued.plain)
    assert repos[2].get(issued.token.id).last_used_at == NOW


class CountedUsers(InMemoryUserRepository):
    """Users that count how often they were counted."""

    def __init__(self) -> None:
        super().__init__()
        self.counted = 0

    def count(self) -> int:
        self.counted += 1
        return super().count()


@pytest.mark.parametrize("presented", [None, "anything", "mbx_" + "a" * 64])
def test_without_a_user_every_call_asks_for_setup_and_counts_no_failure(
    repos, presented: str | None
) -> None:
    service = AuthService(*repos, passwords())
    source = "203.0.113.9"
    for _ in range(20):
        with pytest.raises(SetupRequiredError, match="create-admin"):
            service.authenticate(presented, source=source)
    assert not service.lockouts.is_locked_out(source)


def test_a_valid_token_counts_no_users(repos, clock: Clock) -> None:
    _, roles, tokens = repos
    users = CountedUsers()
    users.save(User(id="usr_reader", name="reader"))
    service = AuthService(users, roles, tokens, passwords(), clock=clock)
    plain = service.issue_token("usr_reader", "laptop").plain
    users.counted = 0
    assert service.authenticate(plain).user_id == "usr_reader"
    assert users.counted == 0
