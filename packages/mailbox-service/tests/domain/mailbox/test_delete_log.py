"""A delete for good writes one line per request with the count of what
went, never which (docs/mailbox-service/LOGGING.md 5.6). A delete into
the trash, a refused one and one that deleted nothing write none."""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Folder, FolderRole, Grant

from ...conftest import bearer_for, memory_of, relearn

SOURCE = "benethos_mailbox_service.activity.mailbox.erased"


def lines(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == SOURCE]


def test_a_single_delete_for_good_writes_one_line(
    client: TestClient,
    services: Services,
    account_id: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    subjects = [m.subject for m in memory_of(services, account_id).messages]
    url = f"/v1/accounts/{account_id}/messages/m1"
    with caplog.at_level(logging.INFO):
        assert client.delete(url, params={"permanent": True}).status_code == 204
    [line] = lines(caplog)
    assert line.levelno == logging.INFO
    message = line.getMessage()
    assert f"deleted 1 message for good in {account_id}" in message
    assert "m1" not in message.replace(account_id, "")
    assert not any(subject and subject in message for subject in subjects)


def test_a_batch_names_the_count_of_what_went(
    client: TestClient, account_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    body = {"action": "delete", "ids": ["m0", "m1", "m_none"], "permanent": True}
    with caplog.at_level(logging.INFO):
        answer = client.post(f"/v1/accounts/{account_id}/messages/batch", json=body)
    assert [r["ok"] for r in answer.json()["results"]] == [True, True, False]
    [line] = lines(caplog)
    assert f"deleted 2 messages for good in {account_id}" in line.getMessage()


def test_a_batch_that_deleted_nothing_writes_none(
    client: TestClient, account_id: str, caplog: pytest.LogCaptureFixture
) -> None:
    body = {"action": "delete", "ids": ["m_none"], "permanent": True}
    with caplog.at_level(logging.INFO):
        answer = client.post(f"/v1/accounts/{account_id}/messages/batch", json=body)
    assert [r["ok"] for r in answer.json()["results"]] == [False]
    assert lines(caplog) == []


def test_a_delete_into_the_trash_writes_none(
    client: TestClient,
    services: Services,
    account_id: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    memory_of(services, account_id).folders.append(
        Folder(id="f_trash", name="Trash", role=FolderRole.TRASH)
    )
    relearn(services, account_id)
    base = f"/v1/accounts/{account_id}/messages"
    with caplog.at_level(logging.INFO):
        assert client.delete(f"{base}/m1").status_code == 204
        body = {"action": "delete", "ids": ["m0"]}
        answer = client.post(f"{base}/batch", json=body)
    assert [r["ok"] for r in answer.json()["results"]] == [True]
    assert lines(caplog) == []


def test_a_refused_or_missing_delete_writes_none(
    app_client: TestClient,
    services: Services,
    account_id: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    writer = bearer_for(
        services, Grant(accounts=[account_id], allow=["mail.read", "mail.write"])
    )
    deleter = bearer_for(
        services, Grant(accounts=[account_id], allow=["mail.read", "mail.delete"])
    )
    base = f"/v1/accounts/{account_id}/messages"
    with caplog.at_level(logging.INFO):
        answer = app_client.delete(
            f"{base}/m1", params={"permanent": True}, headers=writer
        )
        missing = app_client.delete(
            f"{base}/m_none", params={"permanent": True}, headers=deleter
        )
    assert answer.status_code == 403
    assert missing.status_code == 404
    assert lines(caplog) == []
