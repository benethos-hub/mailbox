"""What the tools that write a message share: its addresses, its
attachments and the message the tool's arguments describe."""

from __future__ import annotations

import base64
import mimetypes
from pathlib import PurePath
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from benethos_mailbox_common.mail import addresses as typed_addresses

from .. import attach
from ..errors import ToolError
from ..service import (
    Address,
    AttachmentSource,
    OutgoingFile,
    Recipient,
    Reference,
    message_body,
)

Addresses = Annotated[
    list[str] | None,
    Field(max_length=100, description="Addresses, plain or as Name <address>"),
]


ReplyTo = Annotated[
    list[str] | None,
    Field(
        max_length=10,
        description="Where answers should go instead of this account's address",
    ),
]


OriginalId = Annotated[
    str | None,
    Field(
        description="A mail of that account to answer or forward, by its id. "
        "The recipients of a reply and the quote follow from it"
    ),
]


Action = Annotated[
    Literal["reply", "reply_all", "forward"],
    Field(
        description="With original_id: reply to its sender, reply_all to "
        "everyone it went to, or forward it"
    ),
]


Subject = Annotated[
    str,
    Field(
        description="The subject. Left empty with original_id: the original's, "
        "after Re: or Fwd:"
    ),
]


Quote = Annotated[
    bool,
    Field(
        description=(
            "With original_id: false adds nothing of the original, no quote of a"
            " reply and no forwarded message. The link to it stays"
        )
    ),
]


ForwardAs = Annotated[
    Literal["inline", "attachment"],
    Field(
        description=(
            "A forward: inline quotes the original below the text with its"
            " attachments, attachment attaches it unchanged as a file"
        )
    ),
]


Text = Annotated[str, Field(description="The body as plain text")]


Html = Annotated[
    str | None,
    Field(
        description=(
            "The body as HTML, for formatting. Inline styles only (style=...),"
            " since many mail programs drop <style> blocks. Without text, the text"
            " part is made from it"
        )
    ),
]


# What the token program says of a file to attach by its source, which
# may be a path or a URL.
SOURCE = (
    "A path on the machine this server runs on, or an https "
    "URL another service handed out. The server reads the file itself, so "
    "its content does not pass through you. Only from the folders and the "
    "addresses its operator allowed, a bare file name looked for in each "
    "folder. A refusal names them. In place of data, for a file that "
    "exists already"
)
ATTACHMENTS = (
    "Files to attach, each by its content, a path or a URL, "
    "25 MiB together at most. Over HTTP a call takes 4 MiB, about 2.9 MiB "
    "of files by their content"
)

# What a program per caller says in their place: it fetches a file by a
# URL alone, below the addresses the mail service allows the caller.
BY_URL = {
    SOURCE: (
        "An https URL another service handed out. The server fetches the "
        "file itself, so its content does not pass through you. Only below "
        "the addresses the mail service allows you, which a refusal names. "
        "In place of data, for a file that exists already"
    ),
    ATTACHMENTS: (
        "Files to attach, each by its content or a URL, "
        "25 MiB together at most. Over HTTP a call takes 4 MiB, about 2.9 MiB "
        "of files by their content"
    ),
    # The words of create_draft, update_draft and send_message.
    "content, path or URL": "content or URL",
}


# The types of the endings Python knows, without those this machine adds,
# so a name gives the same type everywhere.
_TYPES = mimetypes.MimeTypes().types_map[True]
_BYTES = "application/octet-stream"


class NewFile(BaseModel):
    """A new file to attach, by its content or by where the server reads
    it from."""

    filename: str = Field(
        min_length=1, max_length=200, description="The name the recipient sees"
    )
    content_type: str | None = Field(
        default=None,
        description="Its type, e.g. text/calendar, text/csv, application/pdf. "
        "Left out, it follows from the ending of filename, else "
        "application/octet-stream",
    )
    data: str | None = Field(
        default=None,
        description="The content, base64-encoded. In place of source, for a "
        "small file you made, such as an invitation",
    )
    source: str | None = Field(
        default=None,
        min_length=1,
        max_length=2000,
        description=SOURCE,
    )


class FromMessage(BaseModel):
    """An attachment of another mail of the same account."""

    message_id: str = Field(description="The mail that carries it")
    attachment_id: str = Field(description="As get_message lists it")


Attachments = Annotated[
    list[NewFile] | None,
    Field(max_length=20, description=ATTACHMENTS),
]


AttachFrom = Annotated[
    list[FromMessage] | None,
    Field(
        max_length=20,
        description=(
            "Attachments of other mail of this account, attached as they are,"
            " before attachments. Needs the right to read that mail"
        ),
    ),
]


def recipients(addresses: list[str] | None) -> list[Recipient]:
    """``Name <address>`` or plain addresses, as the model wrote them,
    one in each."""
    found: list[Recipient] = []
    for value in addresses or []:
        typed = typed_addresses.parsed(value)
        if len(typed) != 1 or "@" not in typed[0].email:
            raise ToolError(f"not an address: {value}")
        found.append(Address(typed[0].email, typed[0].name))
    return found


async def files(attachments: list[NewFile] | None) -> list[OutgoingFile]:
    """The files the model gave, decoded or read, all of them before the
    API is called. A file read counts against what the files before it
    left of the size the service takes."""
    found = []
    used = 0
    for attachment in attachments or []:
        data = await _content(attachment, attach.MAX_BYTES - used)
        used += len(data)
        kind = attachment.content_type or content_type(attachment.filename)
        found.append(OutgoingFile(attachment.filename, data, kind))
    return found


def content_type(filename: str) -> str:
    """The type the ending of ``filename`` names, else that of unknown
    bytes. Never what another server says of the file."""
    return _TYPES.get(PurePath(filename).suffix.lower(), _BYTES)


async def _content(attachment: NewFile, left: int) -> bytes:
    """The bytes of one file, by its data or its source, never both."""
    name = attachment.filename
    if (attachment.data is None) == (attachment.source is None):
        raise attach.refused(
            name,
            "give its data or its source, exactly one of them.",
            "the arguments were refused",
        )
    if attachment.source is not None:
        return await attach.read(attachment.source, name, left)
    try:
        return base64.b64decode(attachment.data or "", validate=True)
    except ValueError:
        # binascii.Error is one, and a character beyond ASCII another.
        raise ToolError(f"not base64: the data of {name}") from None


async def composed(
    to: list[str] | None,
    cc: list[str] | None,
    bcc: list[str] | None,
    subject: str,
    text: str,
    html: str | None,
    original_id: str | None,
    action: Action,
    *,
    reply_to: list[str] | None = None,
    quote: bool = True,
    forward_as: Literal["inline", "attachment"] = "inline",
    attachments: list[NewFile] | None = None,
    attach_from: list[FromMessage] | None = None,
) -> dict[str, Any]:
    """The message the tool's arguments describe."""
    return message_body(
        to=recipients(to),
        cc=recipients(cc),
        bcc=recipients(bcc),
        subject=subject,
        text=text,
        html=html,
        reference=(
            Reference(original_id, action, forward_as=forward_as, quote=quote)
            if original_id is not None
            else None
        ),
        reply_to=recipients(reply_to),
        attachments=await files(attachments),
        attachments_from=[
            AttachmentSource(source.message_id, source.attachment_id)
            for source in attach_from or []
        ],
    )
