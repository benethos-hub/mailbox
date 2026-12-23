"""How large a mail may get: the files a draft keeps count with the new
ones, a forward's come on top, and no mail is larger than the service
reads. On the IMAP fake, which keeps the bytes of a draft."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import (
    DraftMessage,
    MessageReference,
    OutgoingAttachment,
    OutgoingMessage,
    Recipient,
)
from benethos_mailbox_service.domain.mailbox.outgoing import Outgoing, checks
from benethos_mailbox_service.errors import BadRequestError

from ....conformance_helpers import Box, box, mail, services_of
from ....conftest import ADMIN

BOB = [Recipient(email="bob@example.com")]


@pytest.fixture
def imap() -> Box:
    return box("imap")


@pytest.fixture
def account(imap: Box, monkeypatch: pytest.MonkeyPatch) -> tuple[Services, str]:
    return services_of(imap, monkeypatch)


def _file(size: int) -> OutgoingAttachment:
    return OutgoingAttachment(
        filename="a.bin", content_type="application/pdf", data=b"QUFB" * (size // 3)
    )


async def _stored(outgoing: Outgoing, account_id: str, size: int) -> str:
    draft = DraftMessage(to=BOB, subject="One", attachments=[_file(size)])
    return (await outgoing.create_draft(ADMIN, account_id, draft)).id


async def test_the_files_a_draft_keeps_count(
    account: tuple[Services, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    services, account_id = account
    mailbox = services.mailbox
    monkeypatch.setattr(checks, "MAX_ATTACHMENT_BYTES", 90)
    draft_id = await _stored(mailbox.outgoing, account_id, 60)
    more = DraftMessage(to=BOB, subject="Two", attachments=[_file(60)])

    async def replaced(new: DraftMessage, keep: list[str]) -> list[int]:
        await mailbox.outgoing.update_draft(
            ADMIN, account_id, draft_id, new, keep_attachments=keep
        )
        found = await mailbox.get_message(ADMIN, account_id, draft_id)
        return [each.size for each in found.attachments]

    with pytest.raises(BadRequestError, match="those kept included"):
        await replaced(more, ["att_0"])
    stored = await mailbox.get_message(ADMIN, account_id, draft_id)
    assert (stored.subject, len(stored.attachments)) == ("One", 1)
    fits = more.model_copy(update={"attachments": [_file(30)]})
    assert await replaced(fits, ["att_0"]) == [60, 30]
    assert await replaced(more, []) == [60]


async def test_a_draft_larger_than_allowed_is_saved_with_fewer_files(
    account: tuple[Services, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One another mail client made."""
    services, account_id = account
    outgoing = services.mailbox.outgoing
    draft = DraftMessage(to=BOB, attachments=[_file(60), _file(60)])
    draft_id = (await outgoing.create_draft(ADMIN, account_id, draft)).id
    monkeypatch.setattr(checks, "MAX_ATTACHMENT_BYTES", 90)
    text = DraftMessage(to=BOB, text="Now with a text.")
    with pytest.raises(BadRequestError):
        await outgoing.update_draft(
            ADMIN, account_id, draft_id, text, keep_attachments=["att_0", "att_1"]
        )
    await outgoing.update_draft(
        ADMIN, account_id, draft_id, text, keep_attachments=["att_1"]
    )


async def test_no_mail_is_larger_than_the_service_reads(
    imap: Box, account: tuple[Services, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    services, account_id = account
    outgoing = services.mailbox.outgoing
    imap.put(mail("Offer", file=b"x" * 3000))
    page = await services.mailbox.list_messages(
        ADMIN, account_id, folder_id="inbox", limit=1, cursor=None
    )
    forward = OutgoingMessage(
        to=BOB,
        reference=MessageReference(message_id=page.items[0].id, action="forward"),
        attachments=[_file(60)],
    )
    # The files of the original come on top of what a caller may attach.
    monkeypatch.setattr(checks, "MAX_ATTACHMENT_BYTES", 90)
    await outgoing.send_message(ADMIN, account_id, forward)
    assert imap.smtp is not None and len(imap.smtp.sent) == 1
    monkeypatch.setattr(checks, "MAX_MESSAGE_BYTES", 3000)
    with pytest.raises(BadRequestError, match="as a whole"):
        await outgoing.send_message(ADMIN, account_id, forward)
    with pytest.raises(BadRequestError, match="as a whole"):
        await outgoing.create_draft(ADMIN, account_id, forward)
    assert len(imap.smtp.sent) == 1 and not imap.fake.folders["Drafts"].messages
