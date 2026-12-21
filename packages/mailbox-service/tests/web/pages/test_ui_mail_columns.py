"""The columns of a mail list: sent mail and drafts by their recipients,
every other folder by its sender. A draft opens the mail form from its
folder as from Drafts."""

from __future__ import annotations

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Address

from ...conftest import memory_of


def _sent(services: Services, account_id: str) -> None:
    """The first message sent to three people."""
    message = memory_of(services, account_id).messages[0]
    message.folder_ids = ["sent"]
    message.to = [
        Address(name="Ann", email="ann@example.org"),
        Address(email="bo@example.org"),
        Address(name="Cy", email="cy@example.org"),
    ]


def test_a_sent_folder_lists_by_the_recipients(
    ui: TestClient, services: Services, account_id: str
) -> None:
    _sent(services, account_id)
    sent = ui.get(f"/ui/accounts/{account_id}/mail?folder=sent").text
    assert "<th>To</th>" in sent and "<th>From</th>" not in sent
    assert '<span class="line">Ann, bo@example.org and 1 more</span>' in sent
    assert 'title="Ann &lt;ann@example.org&gt;, bo@example.org, Cy' in sent
    # Mail search of the sent folder as well, and the inbox by the sender.
    assert "<th>To</th>" in ui.get("/ui/mail?folder=sent").text
    inbox = ui.get(f"/ui/accounts/{account_id}/mail?folder=inbox").text
    assert "<th>From</th>" in inbox and "<th>To</th>" not in inbox


def test_the_drafts_page_lists_by_the_recipients(
    ui: TestClient, services: Services, account_id: str
) -> None:
    _sent(services, account_id)
    memory_of(services, account_id).messages[0].folder_ids = ["drafts"]
    drafts = ui.get(f"/ui/accounts/{account_id}/drafts").text
    assert "<th>To</th>" in drafts and "<th>From</th>" not in drafts
    assert "Ann, bo@example.org and 1 more" in drafts
    folder = ui.get(f"/ui/accounts/{account_id}/mail?folder=drafts").text
    assert "<th>To</th>" in folder


def test_a_draft_in_its_folder_opens_the_mail_form(
    ui: TestClient, services: Services, account_id: str
) -> None:
    memory_of(services, account_id).messages[0].folder_ids = ["drafts"]
    for url in (
        f"/ui/accounts/{account_id}/mail?folder=drafts",
        "/ui/mail?folder=drafts",
    ):
        listed = ui.get(url).text
        assert f'href="/ui/accounts/{account_id}/drafts/m0"' in listed, url
        assert "/mail/m0" not in listed
    # Another folder opens a message's page.
    inbox = ui.get(f"/ui/accounts/{account_id}/mail?folder=inbox").text
    assert f"/ui/accounts/{account_id}/mail/m1?list=" in inbox
