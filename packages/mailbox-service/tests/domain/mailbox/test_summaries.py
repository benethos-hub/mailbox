"""POST .../messages/summaries, the summaries of messages named by id:
in the order asked, the missing left out, a message another program
moved followed with one pass for all, and the grants and their
folders."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Folder, Grant
from benethos_mailbox_service.domain.rights.access import Access
from benethos_mailbox_service.errors import ForbiddenError

from ...conftest import ADMIN, memory_of
from ...imap_fake import FakeMailBox, make_message
from ..sync_helpers import ids_by_subject

PRIVATE = Folder(id="f_priv", name="Private")


def reader(account_id: str, folders: list[str] | None = None) -> Access:
    grant = Grant(
        accounts=[account_id], allow=["get_message_summaries"], folders=folders
    )
    return Access("u", "u", [grant])


def test_the_api_answers_the_found_in_the_order_asked(
    client: TestClient, account_id: str
) -> None:
    answer = client.post(
        f"/v1/accounts/{account_id}/messages/summaries",
        json={"ids": ["m1", "nope", "m0", "m1"]},
    )
    assert answer.status_code == 200
    items = answer.json()["items"]
    assert [m["id"] for m in items] == ["m1", "m0"]
    assert items[0]["subject"] == "Invoice 1"


@pytest.mark.parametrize("ids", [[], ["m0"] * 101])
def test_the_api_takes_one_to_a_hundred_ids(
    client: TestClient, account_id: str, ids: list[str]
) -> None:
    answer = client.post(
        f"/v1/accounts/{account_id}/messages/summaries", json={"ids": ids}
    )
    # The validation error of every route, as for a batch.
    assert answer.status_code == 422
    assert answer.json()["detail"][0]["loc"] == ["body", "ids"]


async def test_in_the_order_asked_each_once_the_unknown_left_out(
    services: Services, account_id: str
) -> None:
    found = await services.mailbox.get_message_summaries(
        ADMIN, account_id, ["m3", "m1", "nope", "m3", "m0"]
    )
    assert [m.id for m in found] == ["m3", "m1", "m0"]
    assert all(m.account_id == account_id for m in found)
    assert found[0].subject == "Invoice 3"


async def test_the_right_is_needed(services: Services, account_id: str) -> None:
    other = Access("u", "u", [Grant(accounts=[account_id], allow=["get_message"])])
    with pytest.raises(ForbiddenError, match="get_message_summaries"):
        await services.mailbox.get_message_summaries(other, account_id, ["m0"])


async def test_out_of_reach_reads_as_unknown(
    services: Services, account_id: str
) -> None:
    memory = memory_of(services, account_id)
    memory.folders.append(PRIVATE)
    memory.messages[1] = memory.messages[1].model_copy(
        update={"folder_ids": [PRIVATE.id]}
    )
    found = await services.mailbox.get_message_summaries(
        reader(account_id, ["inbox"]), account_id, ["m0", "m1", "nope"]
    )
    assert [m.id for m in found] == ["m0"]


async def test_a_caller_reaching_every_folder_asks_for_none(
    services: Services, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    memory = memory_of(services, account_id)
    asked: list[None] = []

    async def counted() -> list[Folder]:
        asked.append(None)
        return []

    monkeypatch.setattr(memory, "list_folders", counted)
    found = await services.mailbox.get_message_summaries(
        reader(account_id), account_id, ["m0", "m1"]
    )
    assert [m.id for m in found] == ["m0", "m1"]
    assert asked == []


async def test_moved_by_another_program_found_with_one_pass(
    imap_services: Services,
    imap_account_id: str,
    imap_server: FakeMailBox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imap_server.add("INBOX", 5, make_message("Mail 5"))
    ids = await ids_by_subject(imap_services, imap_account_id)
    for uid in range(1, 6):
        imap_server.other_client_moves("INBOX", uid, "Archive", uid)
    sync = imap_services.sync
    real = sync.follow
    passes: list[int] = []

    async def counted(account_id: str, natives: dict[str, str]) -> dict[str, str]:
        passes.append(len(natives))
        return await real(account_id, natives)

    monkeypatch.setattr(sync, "follow", counted)
    wanted = [ids[f"Mail {n}"] for n in range(1, 6)]
    found = await imap_services.mailbox.get_message_summaries(
        ADMIN, imap_account_id, wanted
    )
    assert [m.id for m in found] == wanted
    assert [m.subject for m in found] == [f"Mail {n}" for n in range(1, 6)]
    assert passes == [5]


async def test_a_folder_renamed_by_another_program_is_followed(
    imap_services: Services,
    imap_account_id: str,
    imap_server: FakeMailBox,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imap_server.add("Archive", 1, make_message("Filed"))
    ids = await ids_by_subject(imap_services, imap_account_id)
    page = await imap_services.mailbox.list_messages(
        ADMIN, imap_account_id, folder_id="all", limit=50, cursor=None
    )
    filed = next(m.id for m in page.items if m.subject == "Filed")
    imap_server.folders["Ablage"] = imap_server.folders.pop("Archive")
    sync = imap_services.sync
    real = sync.follow
    passes: list[int] = []

    async def counted(account_id: str, natives: dict[str, str]) -> dict[str, str]:
        passes.append(len(natives))
        return await real(account_id, natives)

    monkeypatch.setattr(sync, "follow", counted)
    wanted = [ids["Mail 1"], filed]
    found = await imap_services.mailbox.get_message_summaries(
        ADMIN, imap_account_id, wanted
    )
    assert [m.subject for m in found] == ["Mail 1", "Filed"]
    assert passes == [1]
