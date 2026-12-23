"""The audit of administration (docs/mailbox-service/AUDIT.md): which activities it
keeps, what a record says, who reads it, and how long it keeps it."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import (
    ActivityFilter,
    ActivityRecord,
    Before,
    Grant,
    ProviderType,
)
from benethos_mailbox_service.data.storage import (
    AuditRepository,
    InMemoryAuditRepository,
    Repositories,
)
from benethos_mailbox_service.domain.activity import (
    SERVICE,
    ActivityLog,
    Actor,
    Audit,
    changes,
)
from benethos_mailbox_service.domain.activity import users as said
from benethos_mailbox_service.domain.rights.access import Access
from benethos_mailbox_service.errors import (
    BadRequestError,
    ForbiddenError,
    StorageError,
    UnauthorizedError,
)

from ...clocks import Clock
from ...conftest import ADMIN, bearer_for
from ...source_helpers import REPOSITORY
from .activity_helpers import activities

AUDIT_MD = REPOSITORY / "docs" / "mailbox-service" / "AUDIT.md"
NOW = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)
READER = Grant(accounts=["*"], allow=["mail.read"])


def kept(services: Services, **wanted: object) -> list[ActivityRecord]:
    matching = ActivityFilter.model_validate(wanted) if wanted else None
    return services.audit.list_activity(ADMIN, limit=100, matching=matching).items


def test_the_activities_kept_are_those_audit_md_names() -> None:
    text = AUDIT_MD.read_text(encoding="utf-8")
    section = text.partition("## 2. What is audited")[2].partition("\n## ")[0]
    named = set(re.findall(r"`(\w+\.\w+)`", section))
    assert named == {cls.kind() for cls in activities() if cls.audited}


def test_what_a_person_did_is_kept_with_who_how_and_what(services: Services) -> None:
    anna = services.users.create_user(ADMIN, "Anna", [], [READER])
    issued = services.tokens.create_token(ADMIN, anna.id, "laptop")
    token, plain = issued.token, issued.plain
    services.tokens.revoke_token(ADMIN, anna.id, token.id)
    records = kept(services)
    assert [r.activity for r in records] == [
        "users.token_revoked",
        "users.token_issued",
        "users.created",
    ]
    assert [r.record for r in records] == [token.id, token.id, anna.id]
    first = records[-1]
    assert first.id.startswith("evt_")
    assert (first.user_id, first.user_name, first.credential) == (
        ADMIN.user_id,
        "test admin",
        "password",
    )
    assert first.outcome == "done"
    # Who is in its own fields, not in the detail.
    assert first.detail == (
        f"created user Anna ({anna.id}): roles none, 1 grant, signs in to the API"
    )
    assert all(plain not in r.detail for r in records)


def test_a_token_and_the_host_are_named_as_the_credential(
    services: Services,
) -> None:
    access = Access(
        "usr_1",
        "Claude Desktop",
        [],
        "tok_1",
        service=["admin"],
        credential_name="laptop",
        source="10.0.0.7",
    )
    services.roles.create_role(access, "readers", [READER])
    by_token = kept(services, activity="users.role_created")[0]
    assert (by_token.credential, by_token.source) == ("token:tok_1", "10.0.0.7")


async def test_a_command_on_the_host(services: Services) -> None:
    await services.users.create_admin("admin")
    record = kept(services, activity="users.created")[0]
    assert (record.user_id, record.user_name, record.credential) == (
        None,
        "the host",
        "host",
    )


async def test_a_control_character_that_was_typed_stands_as_its_escape(
    services: Services,
) -> None:
    """As in the line of the log: PostgreSQL takes no NUL in a text."""
    old = Access("usr_old", "old\x14name", [], service=["admin"])
    with pytest.raises(BadRequestError):
        await services.accounts.create(old, ProviderType.MEMORY, "a\x00\nb")
    [record] = kept(services, activity="accounts.connect_failed")
    assert r"could not connect a\x00\nb (memory)" in record.detail
    assert record.user_name == r"old\x14name"


async def test_a_failed_sign_in_keeps_no_name_that_was_typed(
    services: Services,
) -> None:
    anna = services.users.create_user(ADMIN, "Anna", [], [], ui_sign_in=True)
    with pytest.raises(UnauthorizedError):
        await services.auth.sign_in("hunter2-typed-here", "x", source="10.0.0.9")
    with pytest.raises(UnauthorizedError):
        await services.auth.sign_in("Anna", "wrong", source="10.0.0.9")
    unknown, known = kept(services, activity="auth.sign_in_failed")[::-1]
    assert unknown.outcome == known.outcome == "refused"
    assert (unknown.user_id, unknown.user_name, unknown.credential) == (
        None,
        "someone",
        None,
    )
    assert unknown.source == "10.0.0.9"
    assert "an unknown name" in unknown.detail
    assert "hunter2" not in unknown.detail
    assert unknown.record is None
    assert known.record == anna.id


def test_what_the_service_does_alone_is_not_kept(services: Services) -> None:
    services.activity.record(changes.ChangesPurged(by=SERVICE, count=3, before=NOW))
    assert kept(services) == []


def test_the_filters_and_the_pages(services: Services) -> None:
    anna = services.users.create_user(ADMIN, "Anna", [], [READER])
    services.roles.create_role(ADMIN, "readers", [READER])
    bea_access = Access("usr_bea", "Bea", [], service=["admin"])
    services.users.update_user(bea_access, anna.id, name="Anna B")
    assert [r.activity for r in kept(services, activity="users.role_created")] == [
        "users.role_created"
    ]
    # An area holds its names, and a part of a name is none.
    assert len(kept(services, activity="users")) == 3
    assert kept(services, activity="user") == []
    assert [r.user_name for r in kept(services, user_id="usr_bea")] == ["Bea"]
    assert [r.activity for r in kept(services, record=anna.id)] == [
        "users.changed",
        "users.created",
    ]
    future = datetime.now(UTC) + timedelta(days=1)
    assert kept(services, after=future) == []
    assert len(kept(services, before=future)) == 3

    first = services.audit.list_activity(ADMIN, limit=2)
    assert len(first.items) == 2
    assert first.next_cursor is not None
    rest = services.audit.list_activity(ADMIN, limit=2, cursor=first.next_cursor)
    assert [r.activity for r in rest.items] == ["users.created"]
    assert rest.next_cursor is None
    with pytest.raises(BadRequestError):
        services.audit.list_activity(ADMIN, limit=2, cursor="nonsense")


def test_audit_in_service_reads_it_and_audit_in_a_grant_does_not(
    services: Services,
) -> None:
    reader = Access("usr_r", "R", [], service=["audit"])
    assert services.audit.list_activity(reader, limit=10).items == []
    sends_only = Access("usr_s", "S", [Grant(accounts=["*"], allow=["audit"])])
    with pytest.raises(ForbiddenError):
        services.audit.list_activity(sends_only, limit=10)
    users_read = Access("usr_u", "U", [], service=["users.read"])
    with pytest.raises(ForbiddenError):
        services.audit.list_activity(users_read, limit=10)


def created(clock: Clock) -> said.RoleDeleted:
    return said.RoleDeleted(by=Actor("Anna", "usr_a"), role_id="r", at=clock())


def test_old_records_are_purged_once_an_hour_at_most(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = Clock(NOW)
    store = InMemoryAuditRepository()
    log = ActivityLog(clock, Audit(store, clock, days=1))
    log.record(created(clock))
    clock.now += timedelta(days=2)
    with caplog.at_level(logging.INFO):
        log.record(created(clock))
    assert len(store.list(limit=10, before=None)) == 1
    assert "purged 1 record older than" in caplog.text
    assert "from the audit" in caplog.text
    # Within the hour nothing is purged again, however old.
    clock.now += timedelta(minutes=30)
    log.record(said.RoleDeleted(by=Actor("Anna", "usr_a"), role_id="r", at=NOW))
    assert len(store.list(limit=10, before=None)) == 2


def test_zero_days_keeps_every_record() -> None:
    clock = Clock(NOW)
    store = InMemoryAuditRepository()
    audit = Audit(store, clock, days=0)
    log = ActivityLog(clock, audit)
    log.record(created(clock))
    clock.now += timedelta(days=4000)
    log.record(created(clock))
    assert audit.days == 0
    assert len(store.list(limit=10, before=None)) == 2


def test_a_changed_time_applies_at_the_next_purge() -> None:
    clock = Clock(NOW)
    store = InMemoryAuditRepository()
    days = [30]
    log = ActivityLog(clock, Audit(store, clock, days=lambda: days[0]))
    log.record(created(clock))
    clock.now += timedelta(days=2)
    log.record(created(clock))
    assert len(store.list(limit=10, before=None)) == 2
    # Shorter: the next purge, within the hour, removes the older record.
    days[0] = 1
    clock.now += timedelta(hours=1)
    log.record(created(clock))
    assert len(store.list(limit=10, before=None)) == 2
    # Longer: what is left stays.
    days[0] = 30
    clock.now += timedelta(days=3, hours=1)
    log.record(created(clock))
    assert len(store.list(limit=10, before=None)) == 3
    # 0 while running keeps every record.
    days[0] = 0
    clock.now += timedelta(days=4000)
    log.record(created(clock))
    assert len(store.list(limit=10, before=None)) == 4


class Broken(InMemoryAuditRepository):
    def add(self, record: ActivityRecord) -> None:
        raise OSError("the disk is full")


class Cancelled(InMemoryAuditRepository):
    def add(self, record: ActivityRecord) -> None:
        raise asyncio.CancelledError


def test_a_cancelled_request_is_no_failure_to_keep_a_record(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A cancellation is a BaseException: the recorder lets it through
    instead of logging that a record was not kept."""
    clock = Clock(NOW)
    log = ActivityLog(clock, Audit(Cancelled(), clock))
    with pytest.raises(asyncio.CancelledError):
        log.record(created(clock))
    with (
        pytest.raises(asyncio.CancelledError),
        log.fail_quietly(lambda exc: created(clock)),
    ):
        raise asyncio.CancelledError
    assert "not kept in the audit" not in caplog.text
    assert not caplog.records


def test_a_record_that_cannot_be_kept_is_logged_not_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = Clock(NOW)
    log = ActivityLog(clock, Audit(Broken(), clock))
    with caplog.at_level(logging.INFO):
        log.record(created(clock))
    failed = [r for r in caplog.records if r.name.endswith("system.not_audited")]
    assert [r.levelno for r in failed] == [logging.ERROR]
    assert failed[0].getMessage() == (
        "the service could not keep users.role_deleted in the audit: OSError"
    )
    # The activity's own line is there as well.
    assert "deleted role r" in caplog.text


def test_a_change_whose_record_cannot_be_kept_is_undone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The change and its record go in one transaction (AUDIT.md 4)."""
    from benethos_mailbox_service.assembly import build_services
    from benethos_mailbox_service.config import Settings

    monkeypatch.setenv("MAILBOX_SERVICE_DATA_DIR", str(tmp_path))
    services = build_services(Settings(storage="sqlite"))
    anna = services.users.create_user(ADMIN, "Anna", [], [READER])

    def full(record: ActivityRecord) -> None:
        raise StorageError("the disk is full")

    monkeypatch.setattr(services.repositories.audit, "add", full)
    with caplog.at_level(logging.INFO):
        with pytest.raises(StorageError):
            services.users.create_user(ADMIN, "Bert", [], [READER])
        with pytest.raises(StorageError):
            asyncio.run(services.users.delete_user(ADMIN, anna.id))
    assert services.auth.user_named("Bert") is None
    assert services.auth.user_named("Anna") is not None
    # No line says what did not happen.
    assert "Bert" not in caplog.text and "deleted user" not in caplog.text
    services.close()


def test_the_lines_of_a_block_wait_for_its_end(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock = Clock(NOW)
    log = ActivityLog(clock, Audit(InMemoryAuditRepository(), clock))
    with caplog.at_level(logging.INFO), log.atomic():
        log.record(said.RoleDeleted(by=Actor("Anna", "usr_a"), role_id="kept"))
        with pytest.raises(KeyError), log.atomic():
            log.record(said.RoleDeleted(by=Actor("Anna", "usr_a"), role_id="undone"))
            raise KeyError("the inner part fails")
        assert caplog.records == []
    assert [r.getMessage() for r in caplog.records] == [
        "Anna (usr_a) deleted role kept"
    ]


def test_a_secret_noted_is_masked_in_the_record() -> None:
    from benethos_mailbox_common.log import redact

    redact.note("s3cret-in-an-error")
    clock = Clock(NOW)
    store = InMemoryAuditRepository()
    ActivityLog(clock, Audit(store, clock)).record(
        said.RoleDeleted(by=Actor("A", "usr_a"), role_id="s3cret-in-an-error")
    )
    (record,) = store.list(limit=10, before=None)
    assert "s3cret" not in record.detail


# --- the API ------------------------------------------------------------------


def test_the_api_reads_it_with_audit_in_service(
    client: TestClient, services: Services
) -> None:
    made = client.post("/v1/users", json={"name": "Anna"})
    assert made.status_code == 201
    anna = made.json()["id"]
    page = client.get("/v1/audit", params={"record": anna}).json()
    (record,) = page["items"]
    assert record["activity"] == "users.created"
    assert record["credential"].startswith("token:")
    assert record["outcome"] == "done"
    assert page["next_cursor"] is None
    assert client.get("/v1/audit", params={"activity": "accounts"}).json() == {
        "items": [],
        "next_cursor": None,
    }
    later = client.get("/v1/audit", params={"after": "2999-01-01T00:00:00Z"})
    assert later.json()["items"] == []
    # A time without a zone is not one.
    naive = client.get("/v1/audit", params={"after": "2026-10-05T10:00:00"})
    assert naive.status_code == 422

    users_read = bearer_for(services, service=["users.read"])
    refused = client.get("/v1/audit", headers=users_read)
    assert refused.status_code == 403
    sends = bearer_for(services, Grant(accounts=["*"], allow=["audit"]))
    assert client.get("/v1/audit", headers=sends).status_code == 403
    auditor = bearer_for(services, service=["audit"])
    assert client.get("/v1/audit", headers=auditor).status_code == 200


def test_audit_is_named_in_both_lists_of_the_catalogue(client: TestClient) -> None:
    catalogue = client.get("/v1/permissions").json()
    assert "audit" in catalogue["service"]
    assert catalogue["groups"]["audit"] == [
        "list_sends",
        "list_all_sends",
        "list_activity",
    ]
    made = client.post(
        "/v1/users",
        json={
            "name": "Auditor",
            "service": ["audit"],
            "grants": [{"accounts": ["*"], "allow": ["audit"]}],
        },
    )
    assert made.status_code == 201
    # The operation itself is of the service alone.
    wrong = client.post(
        "/v1/users",
        json={
            "name": "Wrong",
            "grants": [{"accounts": ["*"], "allow": ["list_activity"]}],
        },
    )
    assert wrong.status_code == 400
    assert "right of the service" in wrong.json()["error"]["message"]
    sends = client.post("/v1/users", json={"name": "Sends", "service": ["list_sends"]})
    assert sends.status_code == 400


# --- the stores ---------------------------------------------------------------


@pytest.fixture
def store(repositories: Repositories) -> AuditRepository:
    return repositories.audit


def record(n: int, activity: str, **fields: object) -> ActivityRecord:
    return ActivityRecord.model_validate(
        {
            "id": f"evt_{n}",
            "at": NOW + timedelta(minutes=n),
            "activity": activity,
            "user_id": "usr_a",
            "user_name": "Anna",
            "credential": "password",
            "record": None,
            "source": "10.0.0.1",
            "outcome": "done",
            "detail": "did something",
            **fields,
        }
    )


def test_a_store_filters_pages_and_purges(store: AuditRepository) -> None:
    store.add(record(1, "users.created", record="usr_b"))
    store.add(record(2, "users.token_issued", user_id=None, user_name="the host"))
    store.add(record(3, "users_more.x"))
    store.add(record(4, "auth.sign_in_failed", outcome="refused", credential=None))
    newest = store.list(limit=10, before=None)
    assert [r.id for r in newest] == ["evt_4", "evt_3", "evt_2", "evt_1"]
    assert newest[0] == record(
        4, "auth.sign_in_failed", outcome="refused", credential=None
    )

    def ids(**wanted: object) -> list[str]:
        matching = ActivityFilter.model_validate(wanted)
        return [r.id for r in store.list(limit=10, before=None, matching=matching)]

    # An area, not the start of another one.
    assert ids(activity="users") == ["evt_2", "evt_1"]
    assert ids(activity="users.created") == ["evt_1"]
    assert ids(user_id="usr_a") == ["evt_4", "evt_3", "evt_1"]
    assert ids(record="usr_b") == ["evt_1"]
    assert ids(after=NOW + timedelta(minutes=2), before=NOW + timedelta(minutes=4)) == [
        "evt_3",
        "evt_2",
    ]
    older = store.list(limit=2, before=Before(NOW + timedelta(minutes=3), "evt_3"))
    assert [r.id for r in older] == ["evt_2", "evt_1"]
    assert store.purge(NOW + timedelta(minutes=3)) == 2
    assert [r.id for r in store.list(limit=10, before=None)] == ["evt_4", "evt_3"]


# Fields that name the record an activity is about.
RECORD_FIELDS = {"account", "user", "role_id", "token_id", "webhook_id"}
RECORD_FIELDS |= {"app_id", "link_id"}


def test_every_audited_activity_about_a_record_names_it() -> None:
    import dataclasses

    from benethos_mailbox_service.domain.activity.base import Activity

    for cls in activities():
        fields = {f.name for f in dataclasses.fields(cls)}
        if cls.audited and fields & RECORD_FIELDS:
            assert cls.touched is not Activity.touched, cls.kind()
    deleted = said.RoleDeleted(by=Actor("Anna", "usr_a"), role_id="rol_1", at=NOW)
    assert deleted.touched() == "rol_1"
