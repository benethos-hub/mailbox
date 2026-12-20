"""The repositories of accounts, users, roles and tokens: one contract, the
same tests for the in-memory and the SQLite implementation."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from benethos_mailbox_service.data.models import (
    Account,
    AccountStatus,
    ApiToken,
    Grant,
    ProviderType,
    Role,
    User,
)
from benethos_mailbox_service.data.storage import (
    CallerOfRepositories,
    InMemoryRoleRepository,
    InMemoryTokenRepository,
    InMemoryUserRepository,
    Repositories,
)
from benethos_mailbox_service.data.storage.table import drop_where
from benethos_mailbox_service.errors import ConflictError, NotFoundError

NOW = datetime(2026, 9, 24, 12, 0, tzinfo=UTC)


@pytest.fixture
def stores(repositories: Repositories) -> Repositories:
    return repositories


def test_accounts_round_trip(stores: Repositories) -> None:
    repo = stores.accounts
    account = Account(id="acc_1", provider=ProviderType.IMAP, email="a@example.com")
    repo.add(account, {"host": "imap.example.com", "port": 993, "tls": True})
    assert repo.list() == [account]
    assert repo.get("acc_1") == account
    assert repo.settings("acc_1") == {
        "host": "imap.example.com",
        "port": 993,
        "tls": True,
    }
    repo.set_status("acc_1", AccountStatus.UNREACHABLE)
    assert repo.get("acc_1").status is AccountStatus.UNREACHABLE
    repo.update(account.model_copy(update={"display_name": "Me"}), {"host": "h"})
    assert repo.get("acc_1").display_name == "Me"
    assert repo.settings("acc_1") == {"host": "h"}
    repo.delete("acc_1")
    assert repo.list() == []
    for call in (
        lambda: repo.get("acc_1"),
        lambda: repo.settings("acc_1"),
        lambda: repo.delete("acc_1"),
        lambda: repo.set_status("acc_1", AccountStatus.CONNECTED),
        lambda: repo.update(account, {}),
    ):
        with pytest.raises(NotFoundError, match="account acc_1 not found"):
            call()


def test_an_account_id_is_taken_once(stores: Repositories) -> None:
    account = Account(id="acc_1", provider=ProviderType.IMAP, email="a@example.com")
    stores.accounts.add(account)
    with pytest.raises(ConflictError):
        stores.accounts.add(account.model_copy(update={"email": "b@example.com"}))
    assert stores.accounts.get("acc_1").email == "a@example.com"


def test_a_user_name_is_unique_regardless_of_case(stores: Repositories) -> None:
    repo = stores.users
    repo.save(User(id="usr_1", name="admin"))
    with pytest.raises(ConflictError):
        repo.save(User(id="usr_2", name="ADMIN"))
    repo.save(User(id="usr_1", name="Admin"))
    assert [u.name for u in repo.list()] == ["Admin"]


def test_users_round_trip(stores: Repositories) -> None:
    repo = stores.users
    user = User(
        id="usr_1",
        name="dashboard",
        roles=["reader"],
        grants=[Grant(accounts=["*"], allow=["mail.read"])],
    )
    repo.save(user)
    assert repo.get("usr_1") == user
    assert repo.count() == 1
    repo.save(user.model_copy(update={"disabled": True, "name": "renamed"}))
    assert repo.list()[0].disabled is True
    assert repo.list()[0].name == "renamed"
    repo.delete("usr_1")
    assert repo.count() == 0
    with pytest.raises(NotFoundError, match="user usr_1 not found"):
        repo.get("usr_1")
    with pytest.raises(NotFoundError):
        repo.delete("usr_1")


def test_roles_round_trip(stores: Repositories) -> None:
    repo = stores.roles
    role = Role(id="reader", grants=[Grant(accounts=["acc_a"], allow=["mail.read"])])
    repo.save(role)
    repo.save(role)
    assert repo.list() == [role]
    assert repo.get("reader") == role
    repo.delete("reader")
    with pytest.raises(NotFoundError, match="role reader not found"):
        repo.get("reader")
    with pytest.raises(NotFoundError):
        repo.delete("reader")


def test_users_and_roles_keep_their_places(stores: Repositories) -> None:
    """A list comes in the order the records were added. Saving one
    again keeps its place, one added after a deletion comes last."""
    for name in ("b", "a", "c"):
        stores.users.save(User(id=f"usr_{name}", name=name))
        stores.roles.save(Role(id=f"role_{name}"))
    stores.users.delete("usr_c")
    stores.roles.delete("role_c")
    stores.users.save(User(id="usr_d", name="d"))
    stores.roles.save(Role(id="role_d"))
    stores.users.save(User(id="usr_b", name="b2"))
    stores.roles.save(Role(id="role_b", service=["users.read"]))
    assert [u.id for u in stores.users.list()] == ["usr_b", "usr_a", "usr_d"]
    assert [r.id for r in stores.roles.list()] == ["role_b", "role_a", "role_d"]


def test_accounts_keep_their_places(stores: Repositories) -> None:
    for n in (2, 1, 3):
        stores.accounts.add(
            Account(id=f"acc_{n}", provider=ProviderType.IMAP, email="a@example.com")
        )
    stores.accounts.delete("acc_3")
    stores.accounts.add(
        Account(id="acc_4", provider=ProviderType.IMAP, email="a@example.com")
    )
    stores.accounts.update(stores.accounts.get("acc_2"), {"host": "h"})
    assert [a.id for a in stores.accounts.list()] == ["acc_2", "acc_1", "acc_4"]


def test_the_accounts_of_a_provider_are_counted(stores: Repositories) -> None:
    for n, provider in enumerate(
        (ProviderType.GMAIL, ProviderType.MICROSOFT, ProviderType.GMAIL), 1
    ):
        stores.accounts.add(
            Account(id=f"acc_{n}", provider=provider, email="a@example.org")
        )
    assert stores.accounts.count(ProviderType.GMAIL) == 2
    assert stores.accounts.count(ProviderType.MICROSOFT) == 1
    assert stores.accounts.count(ProviderType.IMAP) == 0


def test_tokens_round_trip(stores: Repositories) -> None:
    stores.users.save(User(id="usr_1", name="u"))
    repo = stores.tokens
    token = ApiToken(
        id="tok_1", user_id="usr_1", name="t", token_hash="h", created_at=NOW
    )
    repo.save(token)
    used = token.model_copy(update={"last_used_at": NOW})
    repo.save(used)
    assert repo.get("tok_1") == used
    assert repo.find_by_hash("h") == used
    assert repo.find_by_hash("other") is None
    assert repo.list_for_user("usr_1") == [used]
    assert repo.list_for_user("usr_2") == []
    with pytest.raises(NotFoundError, match="token tok_9 not found"):
        repo.get("tok_9")
    repo.delete_for_user("usr_1")
    assert repo.list_for_user("usr_1") == []
    with pytest.raises(NotFoundError):
        repo.get("tok_1")


def test_touching_a_token_changes_its_last_use_alone(stores: Repositories) -> None:
    stores.users.save(User(id="usr_1", name="u"))
    repo = stores.tokens
    token = ApiToken(
        id="tok_1", user_id="usr_1", name="t", token_hash="h", created_at=NOW
    )
    repo.save(token)
    revoked = token.model_copy(update={"revoked_at": NOW})
    repo.save(revoked)
    later = datetime(2026, 9, 24, 13, 0, tzinfo=UTC)
    repo.touch("tok_1", later)
    assert repo.get("tok_1") == revoked.model_copy(update={"last_used_at": later})


def test_a_token_hash_is_held_once_and_a_save_replaces_the_whole(
    stores: Repositories,
) -> None:
    stores.users.save(User(id="usr_1", name="u"))
    stores.users.save(User(id="usr_2", name="v"))
    repo = stores.tokens
    token = ApiToken(
        id="tok_1", user_id="usr_1", name="t", token_hash="h", created_at=NOW
    )
    repo.save(token)
    with pytest.raises(ConflictError):
        repo.save(token.model_copy(update={"id": "tok_2"}))
    moved = token.model_copy(update={"user_id": "usr_2", "token_hash": "h2"})
    repo.save(moved)
    assert repo.get("tok_1") == moved
    assert repo.find_by_hash("h") is None
    assert repo.list_for_user("usr_2") == [moved]


def test_drop_where_removes_what_it_picks() -> None:
    rows = {("acc_1", "a"): 1, ("acc_2", "b"): 2, ("acc_1", "c"): 3}
    assert drop_where(rows, lambda key, _: key[0] == "acc_1") == 2
    assert rows == {("acc_2", "b"): 2}
    assert drop_where(rows, lambda _, value: value > 5) == 0


def test_a_token_its_user_and_every_role_at_once(stores: Repositories) -> None:
    stores.roles.save(
        Role(id="readers", grants=[Grant(accounts=["*"], allow=["mail.read"])])
    )
    stores.roles.save(Role(id="admins", service=["admin"]))
    user = User(id="usr_1", name="u", roles=["readers"])
    stores.users.save(user)
    token = ApiToken(
        id="tok_1", user_id="usr_1", name="t", token_hash="h", created_at=NOW
    )
    stores.tokens.save(token)
    found = stores.callers.behind("h")
    assert found is not None
    assert (found.token, found.user) == (token, stores.users.get("usr_1"))
    assert found.roles == stores.roles.list()
    assert [role.id for role in found.roles] == ["readers", "admins"]
    assert stores.callers.behind("other") is None


def test_a_caller_whose_user_is_gone_has_none() -> None:
    users, roles, tokens = (
        InMemoryUserRepository(),
        InMemoryRoleRepository(),
        InMemoryTokenRepository(),
    )
    tokens.save(
        ApiToken(
            id="tok_1", user_id="usr_gone", name="t", token_hash="h", created_at=NOW
        )
    )
    found = CallerOfRepositories(tokens, users, roles).behind("h")
    assert found is not None and found.user is None and found.roles == []
