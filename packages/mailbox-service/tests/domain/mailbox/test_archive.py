"""A move to the role ``archive`` (UNIFORM decision 6.13): into the
archive folder where the account has one, into the server's own ``all``
where it has none, as Gmail's All Mail, which takes the message out of
every other folder. An ``all`` the adapter emulates takes no move, so
there it stays ``501``, as do the other ways of naming ``archive``."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import create_app
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant

from ...conformance_helpers import Box, box, mail, services_of
from ...conftest import bearer_for
from ...imap_fake import FakeFolder


def client_of(
    kind: str,
    monkeypatch: pytest.MonkeyPatch,
    folders: list[str] | None = None,
    **extra: FakeFolder,
) -> tuple[TestClient, str, Box]:
    """A client of one account of ``kind``, its grant narrowed to
    ``folders`` where named, the account's id and its fake."""
    found = box(kind)
    for name, folder in extra.items():
        found.fake.folders[name] = folder
    services, account_id = services_of(found, monkeypatch)
    grant = Grant(
        accounts=[account_id], allow=["mail.read", "mail.write"], folders=folders
    )
    client = TestClient(
        create_app(Settings(storage="memory"), services),
        headers=bearer_for(services, grant),
    )
    return client, account_id, found


def first(client: TestClient, account_id: str) -> str:
    listed = client.get(f"/v1/accounts/{account_id}/messages").json()["items"]
    return str(listed[0]["id"])


def test_gmail_archives_into_all_mail(monkeypatch: pytest.MonkeyPatch) -> None:
    client, account_id, found = client_of("gmail", monkeypatch)
    fake = found.fake
    work = fake.new_label("Work")
    fake.add_message(labels=("INBOX", work), subject="Both")
    message_id = first(client, account_id)
    url = f"/v1/accounts/{account_id}/messages/{message_id}"
    assert client.patch(url, json={"add_keywords": ["due"]}).status_code == 200
    archived = client.patch(url, json={"folder_ids": ["archive"]})
    assert archived.status_code == 200, archived.text
    body = archived.json()
    assert (body["id"], body["folder_ids"]) == (message_id, ["ALL_MAIL"])
    assert body["keywords"] == ["due"]


@pytest.mark.parametrize(
    "change",
    [{"add_folder_ids": ["archive"]}, {"remove_folder_ids": ["archive"]}],
)
def test_gmail_has_no_archive_to_join_or_leave(
    monkeypatch: pytest.MonkeyPatch, change: dict[str, list[str]]
) -> None:
    client, account_id, found = client_of("gmail", monkeypatch)
    found.fake.add_message()
    url = f"/v1/accounts/{account_id}/messages/{first(client, account_id)}"
    refused = client.patch(url, json=change)
    assert refused.status_code == 501, refused.text
    listed = client.get(
        f"/v1/accounts/{account_id}/messages", params={"folder": "archive"}
    )
    assert listed.status_code == 501


def test_an_archive_folder_takes_the_move(monkeypatch: pytest.MonkeyPatch) -> None:
    client, account_id, found = client_of(
        "imap", monkeypatch, Archived=FakeFolder(flags=("\\Archive",))
    )
    found.put(mail("Old"))
    folders = client.get(f"/v1/accounts/{account_id}/folders").json()
    archive = next(f["id"] for f in folders if f.get("role") == "archive")
    url = f"/v1/accounts/{account_id}/messages/{first(client, account_id)}"
    moved = client.patch(url, json={"folder_ids": ["archive"]})
    assert moved.status_code == 200, moved.text
    assert moved.json()["folder_ids"] == [archive]


def test_an_emulated_all_takes_no_archive(monkeypatch: pytest.MonkeyPatch) -> None:
    client, account_id, found = client_of("imap", monkeypatch)
    found.put(mail("Old"))
    url = f"/v1/accounts/{account_id}/messages/{first(client, account_id)}"
    refused = client.patch(url, json={"folder_ids": ["archive"]})
    assert refused.status_code == 501, refused.text
    assert "no archive folder" in refused.json()["error"]["message"]


def test_a_narrowed_grant_answers_archive_as_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Under a grant narrowed to the inbox, a move to ``archive`` answers
    what a move to ``all`` answers."""
    client, account_id, found = client_of("gmail", monkeypatch, folders=["inbox"])
    found.fake.add_message()
    url = f"/v1/accounts/{account_id}/messages/{first(client, account_id)}"
    to_all = client.patch(url, json={"folder_ids": ["all"]})
    to_archive = client.patch(url, json={"folder_ids": ["archive"]})
    assert to_archive.status_code == to_all.status_code
    assert to_archive.json() == to_all.json()
