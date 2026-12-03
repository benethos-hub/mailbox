"""The status of the service through the API (`GET /v1/status`)."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import (
    Account,
    AccountStatus,
    Grant,
    ProviderType,
)
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.domain.sync import SyncState
from benethos_mailbox_service.domain.sync.worker import WorkerState
from benethos_mailbox_service.domain.system import (
    AccountHealth,
    Attention,
    OutboxCounts,
    ServiceStatus,
)
from benethos_mailbox_service.web.api.schemas import ServiceStatus as Answer

from ...conftest import ADMIN, bearer_for, create_account

AT = datetime(2026, 10, 6, 12, tzinfo=UTC)


def test_the_status_names_the_accounts_the_caller_may_see(
    app_client: TestClient, client: TestClient, services: Services, account_id: str
) -> None:
    other = create_account(services.accounts, ProviderType.MEMORY, "b@example.com").id
    answer = client.get("/v1/status")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["worker"] is None  # switched off in the tests
    assert {a["id"] for a in body["accounts"]} == {account_id, other}
    [mine] = [a for a in body["accounts"] if a["id"] == account_id]
    assert mine["email"] == "me@example.com" and mine["status"] == "connected"
    assert (mine["last_error"], mine["attention"]) == (None, False)

    reader = bearer_for(services, Grant(accounts=[account_id], allow=["accounts.read"]))
    seen = app_client.get("/v1/status", headers=reader).json()["accounts"]
    assert [a["id"] for a in seen] == [account_id]
    for refused in (["mail.read"], ["list_accounts"]):
        headers = bearer_for(services, Grant(accounts=["*"], allow=refused))
        assert app_client.get("/v1/status", headers=headers).status_code == 403


def test_the_worker_names_how_many_it_watches_not_which() -> None:
    account = Account(id="acc_a", provider=ProviderType.IMAP, email="a@example.com")
    failed = SyncState(last_sync_at=AT, last_error="503 from server", last_error_at=AT)
    status = ServiceStatus(
        accounts=[AccountHealth(account, failed, synced=True, watching=True)],
        worker=WorkerState(
            interval=300,
            push=True,
            last_pass_at=AT,
            watching=frozenset({"acc_a", "acc_hidden"}),
            watchers=10,
        ),
        webhooks=[],
    )
    answer = Answer.of(status).model_dump(mode="json")
    assert answer["worker"] == {
        "interval": 300,
        "push": True,
        "last_pass_at": "2026-10-06T12:00:00Z",
        "watchers": 10,
        "watching": 2,
    }
    [health] = answer["accounts"]
    assert (health["watching"], health["attention"]) == (True, True)
    assert health["last_error"] == "503 from server"
    assert "acc_hidden" not in str(answer)


def test_attention_names_what_waits_for_a_person(
    services: Services, account_id: str
) -> None:
    status = services.status
    assert status.attention(ADMIN) == Attention()
    services.repositories.accounts.set_status(account_id, AccountStatus.NEEDS_REAUTH)
    assert status.attention(ADMIN) == Attention(accounts=True)
    # Without the right to see the status, nothing waits for this caller.
    reader = Access("usr_r", "reader", [Grant(accounts=["*"], allow=["mail.read"])])
    assert status.attention(reader) == Attention()


def test_healths_only_of_accounts_whose_status_the_caller_may_see(
    services: Services, account_id: str
) -> None:
    other = create_account(services.accounts, ProviderType.MEMORY, "b@example.com")
    both = services.accounts.list(ADMIN)
    assert set(services.status.healths(ADMIN, both)) == {account_id, other.id}
    narrow = Access(
        "usr_n", "narrow", [Grant(accounts=[account_id], allow=["accounts.read"])]
    )
    assert set(services.status.healths(narrow, both)) == {account_id}


def test_a_send_that_failed_or_whose_outcome_is_unknown_wants_a_look() -> None:
    """A failed send leaves its draft for a person, as an unknown one does;
    one that waits wants nothing."""
    account = Account(id="acc_a", provider=ProviderType.IMAP, email="a@example.com")

    def health(outbox: OutboxCounts) -> AccountHealth:
        return AccountHealth(
            account, SyncState(), synced=True, watching=False, outbox=outbox
        )

    assert not health(OutboxCounts()).attention
    assert not health(OutboxCounts(queued=3)).attention
    assert health(OutboxCounts(unknown=1)).attention
    assert health(OutboxCounts(failed=1)).attention
