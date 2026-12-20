"""Links to an attachment (CONCEPT 6.3): a secret that hands one
attachment to whoever holds it, once, for a short time, so that another
service fetches the file without a token of this one.

A link belongs to the API token that made it, or to the user and the
app of the connection that made it. When it is used, the rights of that
token or that connection are resolved anew, as if it asked. The
secret is shown once and kept as its digest. Every refusal is the same
``NotFoundError``, a locked-out address too, and counts as a wrong
token of the address that tried. A mail server that fails is not the
fetcher's doing: it counts nothing, the link holds still or again, and
the answer is ``ProviderUnavailableError``, to try again while it holds.
A link of a connection asks the authorization server whether the
connection still holds, and the server away is not the fetcher's doing
either: its own error, nothing counted, the link holds.
Where the secret travels, the URL and its path, is the web layer's.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from benethos_mailbox_common.values import secret

from ...common.clock import utc_now
from ...common.retention import PURGE_EVERY
from ...common.settable import Settable, value_now
from ...data.models import AttachmentContent
from ...data.storage import LinkRepository, StoredLink
from ...errors import (
    BadRequestError,
    ConflictError,
    MailboxServiceError,
    NotFoundError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
    StorageUnavailableError,
)
from ..activity import SERVICE, ActivityLog, Actor, someone
from ..activity import mailbox as said
from ..auth import AuthService
from ..rights import Access
from .service import MailboxService

# 96 random bytes are 128 characters of URL-safe text: a link is a
# bearer credential in a URL, and nobody can guess one.
SECRET_BYTES = 96
SECRET_LENGTH = 128
# How long a link holds by default, MAILBOX_SERVICE_LINK_SECONDS.
LINK_SECONDS = 120
# The one answer to every link that does not hand out its attachment.
LINK_GONE = "no such link"
# The answer where the mail server failed and the link holds.
LINK_LATER = "the mail server did not hand out the attachment: try again"

# Whether a user still has an app connected, by the user's and the app's
# id. The authorization server away raises its own error.
StillConnected = Callable[[str, str], Awaitable[bool]]


@dataclass(frozen=True, slots=True)
class SharedLink:
    """A new link: its secret, shown once, when it ends, and what it hands
    out."""

    secret: str
    expires_at: datetime
    content_type: str
    size: int
    filename: str | None


class AttachmentLinks:
    def __init__(
        self,
        store: LinkRepository,
        mailbox: MailboxService,
        auth: AuthService,
        *,
        seconds: Settable[int] = LINK_SECONDS,
        clock: Callable[[], datetime] = utc_now,
        activity: ActivityLog | None = None,
        connected: StillConnected | None = None,
    ) -> None:
        """``seconds`` is how long a link holds at most, read when a link
        is shared: a link keeps the end it was given. ``connected``
        asks whether the connection that made a link still holds where
        the authorization server keeps connections."""
        self._store = store
        self._connected = connected
        self._mailbox = mailbox
        self._auth = auth
        self._seconds = seconds
        self._clock = clock
        self._activity = activity or ActivityLog(clock)
        self._purged_at: datetime | None = None

    @property
    def seconds(self) -> int:
        """How long a link holds at most."""
        return value_now(self._seconds)

    async def share(
        self,
        access: Access,
        account_id: str,
        message_id: str,
        attachment_id: str,
        expires_in: int | None = None,
    ) -> SharedLink:
        """A link to the attachment for ``expires_in`` seconds, by default
        and at most those of the settings. Needs ``get_attachment`` and
        ``share_attachment``, and an API token or a connection, which the
        link belongs to."""
        most = self.seconds
        seconds = most if expires_in is None else expires_in
        if not 1 <= seconds <= most:
            raise BadRequestError(
                f"expires_in is 1 to {most} seconds, as the service is set"
            )
        # A link holds while its token or its connection does. A session
        # of the UI has neither.
        if access.credential_id is None:
            raise BadRequestError(
                "a link is made with an API token or by a connected app"
            )
        app_id = access.connection
        found = await self._mailbox.attachment_to_share(
            access, account_id, message_id, attachment_id
        )
        now = self._clock()
        if self._purged_at is None or now - self._purged_at >= PURGE_EVERY:
            self.purge()
        plain = secret.token(SECRET_BYTES)
        link = StoredLink(
            id=secret.new_id("lnk"),
            secret_hash=secret.digest(plain),
            account_id=account_id,
            message_id=message_id,
            attachment_id=attachment_id,
            token_id=None if app_id is not None else access.credential_id,
            expires_at=now + timedelta(seconds=seconds),
            user_id=access.user_id if app_id is not None else None,
            connection=app_id,
        )
        with self._activity.atomic():
            self._store.add(link)
            self._activity.record(
                said.LinkShared(
                    by=Actor.of(access),
                    link_id=link.id,
                    account_id=account_id,
                    message_id=message_id,
                    attachment_id=attachment_id,
                    seconds=seconds,
                )
            )
        return SharedLink(
            plain, link.expires_at, found.content_type, found.size, found.filename
        )

    async def redeem(self, presented: str, source: str) -> AttachmentContent:
        """The attachment of the link whose secret ``presented`` is, used up.
        ``source`` is the client address that asks. Where the mail server
        fails, ``ProviderUnavailableError`` and the link holds, and so it
        does where the database is away (``StorageUnavailableError``).
        Anything else is ``NotFoundError``, always the same."""
        link, access = await self._found(presented, source)
        claimed: list[bool] = []

        def claim() -> None:
            with self._activity.atomic():
                if not self._store.redeem(link.id, self._clock(), source):
                    raise ConflictError("it was used or ended just now")
                self._activity.record(
                    said.LinkUsed(
                        by=Actor.of(access),
                        link_id=link.id,
                        account_id=link.account_id,
                        message_id=link.message_id,
                        attachment_id=link.attachment_id,
                    )
                )
            claimed.append(True)

        try:
            return await self._mailbox.linked_attachment(
                access, link.account_id, link.message_id, link.attachment_id, claim
            )
        except (ProviderError, ProviderAuthError) as exc:
            if claimed:
                with self._activity.atomic():
                    self._store.release(link.id)
                    self._activity.record(
                        said.LinkReturned(
                            by=Actor.of(access), link_id=link.id, reason=exc.message
                        )
                    )
            raise ProviderUnavailableError(LINK_LATER) from None
        except StorageUnavailableError:
            # The database is away, not the link: it holds, and the
            # address that asks has not failed.
            raise
        except MailboxServiceError as exc:
            raise self._refused(source, link, exc.message) from None

    async def _found(self, presented: str, source: str) -> tuple[StoredLink, Access]:
        """The link whose secret ``presented`` is, and the rights it is
        used with, or the refusal of every link."""
        if self._auth.lockouts.is_locked_out(source):
            raise NotFoundError(LINK_GONE)
        link = (
            self._store.find(secret.digest(presented))
            if len(presented) == SECRET_LENGTH
            else None
        )
        if link is None:
            raise self._refused(source)
        access, why = self._holder(link, source)
        if access is None:
            raise self._refused(source, link, why)
        if not await self._still_connected(link):
            raise self._refused(source, link, "its connection was ended")
        return link, access

    def _holder(self, link: StoredLink, source: str) -> tuple[Access | None, str]:
        """The rights the link is used with, or None and why not."""
        if link.redeemed_at is not None:
            return None, "it was used"
        if link.expires_at <= self._clock():
            return None, "it ended"
        if link.connection is not None and link.user_id is not None:
            access = self._auth.connected.access(link.user_id, link.connection, source)
            if access is None:
                return None, "the user of its connection can no longer connect"
            return access, ""
        if link.token_id is None:
            return None, "it has no token"
        access = self._auth.token_access(link.token_id, source)
        if access is None:
            return None, "its token or the token's user can no longer act"
        return access, ""

    async def _still_connected(self, link: StoredLink) -> bool:
        """Whether the connection that made ``link`` still holds at the
        authorization server. Asked only once the secret matched and the
        link holds here, so nobody without a link makes the service call
        the server. The server away raises its own error: the link holds,
        and nothing counts against the address."""
        if link.connection is None or link.user_id is None:
            return True
        if self._connected is None:
            return True
        return await self._connected(link.user_id, link.connection)

    def _refused(
        self, source: str, link: StoredLink | None = None, why: str = ""
    ) -> NotFoundError:
        """The answer to a link that does not hold, the failure counted for
        ``source``. A secret that is no link's writes no line."""
        self._auth.lockouts.failed(source)
        if link is not None:
            self._activity.record(
                said.LinkRefused(by=someone(source), link_id=link.id, reason=why)
            )
        return NotFoundError(LINK_GONE)

    def purge(self) -> None:
        """Remove the links used or ended, and say how many."""
        now = self._clock()
        count = self._store.purge(now)
        self._purged_at = now
        if count:
            self._activity.record(said.LinksPurged(by=SERVICE, count=count, before=now))
