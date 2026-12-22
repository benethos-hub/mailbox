"""What the agents change through the mailbox service: folders, keywords,
the folder of a message, drafts and their sending, and the links to
attachments."""

from __future__ import annotations

from collections.abc import Awaitable, Iterable

from benethos_mailbox_client import Page, Reference, message_body

from ...errors import MailboxRefusedError
from ...records import FolderRef, MessageRef, SharedFile
from ..answers import sound, sound_or_none
from .asking import Asking
from .paging import items

__all__ = ["Writing"]


class Writing(Asking):
    """The actions on one client of the mailbox service."""

    async def create_folder(self, account_id: str, path: str) -> FolderRef:
        """Make the folder at ``path``, below a parent that exists. Answers
        it with its path. Its parent missing is a refusal, as is a name the
        service already knows in the same case. Another case is not
        refused by the service (measured 2026-11-18), the caller compares."""
        parent_path, _, name = path.rpartition("/")
        parent_id: str | None = None
        if parent_path:
            parent = await self.folder_at(account_id, parent_path)
            if parent is None:
                raise MailboxRefusedError(
                    "the parent folder does not exist", reason="parent_missing"
                )
            parent_id = parent.id
        made = await self._ask(
            lambda: self._client.create_folder(account_id, name, parent_id), account_id
        )
        known = await self.folders(account_id, fresh=True)
        if made.id in known:
            return known[made.id]
        return FolderRef(id=made.id, name=sound(made.name), role=made.role, path=path)

    async def add_keyword(self, ref: MessageRef, keyword: str) -> None:
        await self._ask(
            lambda: self._client.update_message(
                ref.account_id, ref.message_id, add_keywords=[keyword]
            ),
            ref.account_id,
        )

    async def remove_keyword(self, ref: MessageRef, keyword: str) -> None:
        await self._ask(
            lambda: self._client.update_message(
                ref.account_id, ref.message_id, remove_keywords=[keyword]
            ),
            ref.account_id,
        )

    async def move(self, ref: MessageRef, folder_id: str) -> None:
        """Move a message into the folder ``folder_id``, out of the others."""
        await self._ask(
            lambda: self._client.update_message(
                ref.account_id, ref.message_id, folder_ids=[folder_id]
            ),
            ref.account_id,
        )

    async def draft_forward(
        self, ref: MessageRef, recipients: Iterable[str], forward_as: str
    ) -> str:
        """Put a forward of the message to ``recipients`` into the drafts
        folder of its account, ``inline`` or as an ``attachment``, with no
        text of its own: the service sets the subject. Answers the id of
        the draft. Nothing is sent."""
        body = message_body(
            to=[(address, "") for address in recipients],
            cc=[],
            bcc=[],
            subject="",
            text="",
            html=None,
            reference=Reference(ref.message_id, "forward", forward_as=forward_as),
        )
        made = await self._ask(
            lambda: self._client.create_draft(ref.account_id, body), ref.account_id
        )
        return made.id

    async def send_draft(self, account_id: str, draft_id: str, key: str) -> str:
        """Hand the draft ``draft_id`` to the outbox of its account, which
        sends it in the background, tries again while the provider is away,
        and never sends it twice. ``key`` is the ``Idempotency-Key``: the
        same key answers the same job for 24 hours. Answers the id of the
        job. A draft that is gone is refused as a message gone, one that
        waits with a job already or a send the grant does not allow as a
        refusal."""
        job = await self._ask(
            lambda: self._client.queue_draft(account_id, draft_id, key), account_id
        )
        return job.id

    async def send_state(self, account_id: str, job_id: str) -> str:
        """Where the job ``job_id`` of the outbox stands: ``queued``,
        ``sending``, ``copying``, ``sent``, ``failed``, ``unknown`` or
        ``cancelled``. A job the service does not know is a message gone."""
        job = await self._ask(
            lambda: self._client.get_outbox_job(account_id, job_id), account_id
        )
        return job.state

    async def share(self, ref: MessageRef, attachment_id: str) -> SharedFile:
        """A link to the attachment ``attachment_id`` of the message for
        another service, which fetches it once, without a token, in the
        lifetime the service gives. Needs the right ``share_attachment``.
        The link is never logged."""
        made = await self._ask(
            lambda: self._client.share_attachment(
                ref.account_id, ref.message_id, attachment_id
            ),
            ref.account_id,
        )
        return SharedFile(
            url=made.url.get_secret_value(),
            expires_at=made.expires_at,
            filename=sound_or_none(made.filename),
            content_type=made.content_type,
            size=made.size,
        )

    async def forward_drafted(
        self, ref: MessageRef, recipients: Iterable[str]
    ) -> str | None:
        """The id of a forward of the message to exactly ``recipients``
        among the drafts of its account, page by page, or None."""
        wanted = sorted(address.casefold() for address in recipients)
        forwards = (ref.message_id, "forward")

        def read(cursor: str | None) -> Awaitable[Page]:
            return self._ask(
                lambda: self._client.list_drafts(ref.account_id, cursor=cursor),
                ref.account_id,
            )

        async for draft in items(read):
            if sorted(a.email.casefold() for a in draft.to) != wanted:
                continue
            whole = await self._read(ref.account_id, draft.id)
            named = whole.reference
            if named and (named.message_id, named.action) == forwards:
                return draft.id
        return None
