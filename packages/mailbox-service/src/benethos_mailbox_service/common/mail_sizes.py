"""The sizes of a mail, derived once. A message may carry 25 MiB of
attachments. In base64, as a MIME message and a JSON body carry them,
they grow by a third to about 34 MiB, so a whole message, and a request
that carries one, may be 40 MiB, with room for the text and the headers.
An API that answers a whole message in base64 again, as Gmail does
inside JSON, grows it by another third: such an answer may be 40 MiB
times four thirds and one MiB for the JSON around it. The constants
that cap a message at each place take their value from here."""

from __future__ import annotations

from benethos_mailbox_common.values import sizes

# What one message may carry in attachments.
ATTACHMENT_BYTES = 25 * sizes.MIB
# A whole message, or a request body that carries one.
MESSAGE_BYTES = 40 * sizes.MIB
# An answer that carries a whole message in base64.
ENCODED_MESSAGE_BYTES = MESSAGE_BYTES * 4 // 3 + sizes.MIB
