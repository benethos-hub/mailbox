"""The two sizes of a mail: the attachments in base64 fit into a whole
message, and the caps of each place are the two."""

from __future__ import annotations

from benethos_mailbox_service.common import mail_sizes
from benethos_mailbox_service.data.protocols import pop3
from benethos_mailbox_service.data.protocols.http import api
from benethos_mailbox_service.data.protocols.imap import values
from benethos_mailbox_service.domain.mailbox.outgoing import checks
from benethos_mailbox_service.web import limits


def test_the_attachments_in_base64_fit_into_a_whole_message() -> None:
    assert mail_sizes.ATTACHMENT_BYTES * 4 / 3 < mail_sizes.MESSAGE_BYTES


def test_a_whole_message_in_base64_fits_into_an_encoded_answer() -> None:
    assert mail_sizes.MESSAGE_BYTES * 4 / 3 < mail_sizes.ENCODED_MESSAGE_BYTES


def test_each_cap_is_one_of_the_two_sizes() -> None:
    assert checks.MAX_ATTACHMENT_BYTES == mail_sizes.ATTACHMENT_BYTES
    assert (
        api.MAX_BYTES
        == values.MAX_MESSAGE_BYTES
        == pop3.MAX_MESSAGE_BYTES
        == limits.MAX_BODY
        == checks.MAX_MESSAGE_BYTES
        == mail_sizes.MESSAGE_BYTES
    )
