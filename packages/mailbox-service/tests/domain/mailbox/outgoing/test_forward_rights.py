"""A forward passes on no more of its original than the caller may read:
its files need ``get_attachment``, its whole source ``get_message_raw``."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Attachment, Grant

from ....conftest import bearer_for, memory_of

READS_TEXT = ["get_message", "send_message", "create_draft"]
PATHS = pytest.mark.parametrize("path", ["send", "drafts"])


@pytest.fixture
def filed(services: Services, account_id: str) -> str:
    """m0 carries invoice.pdf, m1 no file. Both are in the inbox."""
    memory = memory_of(services, account_id)
    memory.messages[0].attachments.append(
        Attachment(
            id="att_0", filename="invoice.pdf", content_type="application/pdf", size=4
        )
    )
    memory.attachment_data[("m0", "att_0")] = b"%PDF"
    return account_id


class Caller:
    def __init__(
        self, client: TestClient, services: Services, account_id: str, *more: Grant
    ) -> None:
        self._client = client
        self._account_id = account_id
        self._headers = bearer_for(
            services, Grant(accounts=[account_id], allow=READS_TEXT), *more
        )

    def forward(self, path: str, message_id: str = "m0", **fields: Any) -> Response:
        reference = {"message_id": message_id, "action": "forward", **fields}
        return self.post(path, reference=reference)

    def post(self, path: str, **fields: Any) -> Response:
        return self._client.post(
            f"/v1/accounts/{self._account_id}/{path}",
            json={"to": [{"email": "you@example.com"}], "text": "See.", **fields},
            headers=self._headers,
        )


def _refused(answer: Response, right: str) -> bool:
    return answer.status_code == 403 and right in answer.json()["error"]["message"]


@PATHS
def test_the_files_need_the_right_to_read_them(
    app_client: TestClient, services: Services, filed: str, path: str
) -> None:
    caller = Caller(app_client, services, filed)
    source = {"message_id": "m0", "attachment_id": "att_0"}
    # The same file, named by itself and carried by a forward.
    assert _refused(caller.post(path, attachments_from=[source]), "get_attachment")
    assert _refused(caller.forward(path), "get_attachment")
    whole = caller.forward(path, forward_as="attachment")
    assert _refused(whole, "get_message_raw")
    assert not memory_of(services, filed).outbox


@PATHS
def test_what_carries_no_file_needs_no_more_than_the_text(
    app_client: TestClient, services: Services, filed: str, path: str
) -> None:
    caller = Caller(app_client, services, filed)
    assert caller.forward(path, "m1").is_success
    assert caller.forward(path, quote=False).is_success
    assert caller.forward(path, quote=False, forward_as="attachment").is_success
    assert caller.forward(path, action="reply").is_success


@PATHS
@pytest.mark.parametrize(
    ("right", "form"),
    [("get_attachment", "inline"), ("get_message_raw", "attachment")],
)
def test_the_right_counts_in_the_folders_it_reaches(
    app_client: TestClient,
    services: Services,
    filed: str,
    path: str,
    right: str,
    form: str,
) -> None:
    """The original is in the inbox, where the text may be read."""
    elsewhere = Grant(accounts=[filed], allow=[right], folders=["drafts"])
    caller = Caller(app_client, services, filed, elsewhere)
    assert caller.forward(path, forward_as=form).status_code == 404
    assert not memory_of(services, filed).outbox
    there = Grant(accounts=[filed], allow=[right], folders=["inbox"])
    caller = Caller(app_client, services, filed, there)
    assert caller.forward(path, forward_as=form).is_success
