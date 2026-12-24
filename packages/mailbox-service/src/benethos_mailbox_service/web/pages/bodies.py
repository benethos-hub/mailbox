"""The body of a mail as a page shows it: as text, made of its HTML where
it has no text part."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from benethos_mailbox_common.mail import plaintext

from ...common.shown_text import shown_text
from ...data.models import Message
from ...domain.activity import Actor, mailbox
from ...domain.rights import Access
from ..services import services_of

LEFT_OUT = "Left out, no text can be made of its HTML."


@dataclass(frozen=True, slots=True)
class Body:
    """``text`` is ``LEFT_OUT`` where no text can be made of the body."""

    text: str
    left_out: bool = False


async def body_of(
    request: Request, caller: Access, account_id: str, message: Message
) -> Body:
    """The text of ``message``. Its sender chose the body, so one no text
    can be made of is that mail's matter: the rest of the page is shown,
    and the log says which mail it was."""
    try:
        return Body(await shown_text(message.text_body, message.html_body))
    except plaintext.UnreadableError as exc:
        services_of(request).activity.record(
            mailbox.BodyLeftOut(
                by=Actor.of(caller),
                account_id=account_id,
                message_id=message.id,
                reason=str(exc),
            )
        )
        return Body(LEFT_OUT, left_out=True)
