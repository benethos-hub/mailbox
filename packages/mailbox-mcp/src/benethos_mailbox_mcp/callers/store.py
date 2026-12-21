"""The callers of pass-through and the way oauth.

In the fixed way the instance has one caller, its own token's. In
pass-through each caller brings an API token of its own, in the way
oauth the token a connected app got for this instance, and ``Callers``
keeps them: found by the SHA-256 of the token, never by the token, which only
the caller's REST client holds in its headers. A caller is asked for
again at its first request after ``MAILBOX_MCP_RIGHTS_SECONDS``. A token
the service refused is remembered for the window the service counts
failures in, and answered without asking. The longest idle are forgotten
first beyond the bounds.
"""

from __future__ import annotations

import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable

import anyio

from benethos_mailbox_common.values import secret

from .. import __version__
from ..errors import MailboxError, forbidden, missing_right, reason, refused_token
from ..service import ConnectAs, MailboxClient, Me
from .caller import Caller, Named, addresses_of, of, operations_of
from .way import Way

# The source the log has always named, from before the folders.
logger = logging.getLogger("benethos_mailbox_mcp.callers")

# A tool refused for a missing right asks again at most this often.
SOON = 5.0
# How long a token the service refused is answered without asking: the
# service's default window for failed sign-ins, sign_in_lockout_minutes
# of its config.py. tests/test_api_names.py holds the two alike.
REFUSED_FOR = 15 * 60.0
# The most callers and refused tokens kept, and tokens asked for at once.
MOST_CALLERS = 1_000
MOST_REFUSED = 10_000
AT_ONCE = 8
# A caller not asked for this long is forgotten when the next one comes:
# longer than the 30 minutes an idle MCP session is kept. An app's token
# renewed every hour is a new caller, and the old one would stay.
IDLE = 3600.0
# How an API token of the service begins, TOKEN_PREFIX of its
# domain/auth/tokens.py. Any other bearer is the token of a connected
# app (docs/mailbox-service/concept/connect.md).
API_TOKEN_PREFIX = "mbx_"


class TokenRefusedError(Exception):
    """The service refused the token, now or within ``REFUSED_FOR``."""


class BusyError(Exception):
    """``AT_ONCE`` tokens are being asked for already."""


# The tools offered for the operations /v1/me answered, None for a 403.
Offer = Callable[[set[str] | None], tuple[str, ...]]
# Told that a caller is offered other tools than ``before``.
Changed = Callable[[Caller, tuple[str, ...]], Awaitable[None]]


class Callers:
    """The callers of one server in pass-through and the way oauth,
    let in by the door, ``serving.door.caller_door``. ``connect`` makes the
    REST client of a token, ``offer`` the tools for what it may do,
    ``every`` the seconds a caller's rights hold, ``changed`` is told
    when a caller asked again is offered other tools, and ``way`` says
    which tokens are let in."""

    def __init__(
        self,
        connect: ConnectAs,
        offer: Offer,
        every: float,
        changed: Changed | None = None,
        clock: Callable[[], float] = time.monotonic,
        way: Way | None = None,
    ) -> None:
        self._connect, self._offer, self.every = connect, offer, every
        self._changed, self._clock = changed, clock
        self.way = way or Way()
        self._older_told = False
        self._known: OrderedDict[str, Caller] = OrderedDict()
        self._keys: dict[str, str] = {}
        self._refused: OrderedDict[str, float] = OrderedDict()
        self._asking: dict[str, anyio.Event] = {}
        self._trouble: str | None = None

    def __len__(self) -> int:
        return len(self._known)

    def refused(self, token: str) -> bool:
        """Whether the service refused ``token`` within ``REFUSED_FOR``."""
        key = secret.digest(token)
        until = self._refused.get(key)
        if until is None:
            return False
        if self._clock() < until:
            return True
        del self._refused[key]
        return False

    def known(self, token: str) -> Caller | None:
        """The caller of ``token``, while its rights were asked for within
        ``every`` seconds."""
        key = secret.digest(token)
        found = self._known.get(key)
        if found is None or found.asked_at is None:
            return None
        if self._clock() - found.asked_at >= self.every:
            return None
        self._known.move_to_end(key)
        return found

    async def ask(self, token: str) -> Caller:
        """The caller of ``token``, asked at ``/v1/me`` now. Raises
        ``TokenRefusedError`` for a token the service refused, ``BusyError`` while
        ``AT_ONCE`` are asked for, and the client's error when the
        service could not be asked about a token not known before. Two
        requests with one token ask once."""
        key = secret.digest(token)
        while (asking := self._asking.get(key)) is not None:
            await asking.wait()
            found = self.known(token)
            if found is not None:
                return found
            if self.refused(token):
                raise TokenRefusedError
        api_token = token.startswith(API_TOKEN_PREFIX)
        return await self._once(key, lambda: self._connect(token), api_token)

    async def after(self, caller: Caller, exc: MailboxError) -> None:
        """What a tool's error tells of ``caller``'s token: refused, so it
        is forgotten and its next request refused at the door, or a right
        missing, which may have been taken away, so it is asked for again
        at most every ``SOON`` seconds."""
        key = self._keys.get(caller.id)
        if key is None:
            return
        if refused_token(exc):
            logger.warning(
                "the service refused the token%s (HTTP 401): forgotten", of(caller)
            )
            await self._forget(key)
            self._remember_refused(key)
        elif missing_right(exc):
            asked = caller.asked_at
            if asked is None or self._clock() - asked >= SOON:
                try:
                    await self._once(key, self._no_client)
                except (TokenRefusedError, BusyError, MailboxError):
                    return

    async def aclose(self) -> None:
        """Closes every caller's client and forgets them all."""
        for key in list(self._known):
            await self._forget(key)

    async def _once(
        self, key: str, make: Callable[[], MailboxClient], api_token: bool = False
    ) -> Caller:
        """Asks for ``key`` once at a time. Strangers count against
        ``AT_ONCE`` apart from the callers known, so a flood of unknown
        tokens refuses none of them: a known caller due while ``AT_ONCE``
        known ones are asked for goes on with the rights it has."""
        if key in self._asking:
            raise BusyError
        entry = self._known.get(key)
        strangers = sum(1 for k in self._asking if k not in self._known)
        if entry is None and strangers >= AT_ONCE:
            raise BusyError
        if entry is not None and len(self._asking) - strangers >= AT_ONCE:
            return entry
        asking = self._asking[key] = anyio.Event()
        try:
            return await self._ask(key, make, api_token)
        finally:
            del self._asking[key]
            asking.set()

    async def _ask(
        self, key: str, make: Callable[[], MailboxClient], api_token: bool
    ) -> Caller:
        entry = self._known.get(key)
        made = entry.client if entry is not None and entry.client else make()
        try:
            me: Me | None = await made.get_me()
        except MailboxError as exc:
            if refused_token(exc):
                await self._refuse(key, entry, made)
                logger.info("the service refused a token (HTTP 401)")
                raise TokenRefusedError from None
            if not forbidden(exc):
                return await self._troubled(key, entry, made, exc)
            me = None
        why = self.way.refuses(me, api_token)
        if why is not None:
            self._older(me, api_token)
            await self._refuse(key, entry, made)
            logger.info("refused a token (HTTP 401): %s", why)
            raise TokenRefusedError
        caller = entry or await self._add(key, made)
        await self._settle(caller, me, entry is not None)
        if key in self._known:
            # Asked again, so no longer the one idle longest.
            self._known.move_to_end(key)
        return caller

    async def _refuse(
        self, key: str, entry: Caller | None, made: MailboxClient
    ) -> None:
        """Lets go of a token not let in, and remembers it as refused."""
        if entry is None:
            await made.aclose()
        else:
            await self._forget(key)
        self._remember_refused(key)

    def _older(self, me: Me | None, api_token: bool) -> None:
        """Says once that the service is too old for the way oauth: it took
        a token that is not one of its API tokens and named no connection."""
        if not self.way.oauth or api_token or self._older_told:
            return
        if me is None or me.connection is not None:
            return
        self._older_told = True
        logger.warning(
            "mailbox-service named no connection for a connected app's "
            "token: the way oauth needs mailbox-service %s or newer",
            __version__,
        )

    async def _troubled(
        self,
        key: str,
        entry: Caller | None,
        made: MailboxClient,
        exc: MailboxError,
    ) -> Caller:
        """A service that could not be asked: a caller known keeps its
        tools until the next interval, one not known is not let in."""
        said = reason(exc)
        if said != self._trouble:
            logger.warning("could not ask what a token may do%s: %s", of(entry), said)
        self._trouble = said
        if entry is None:
            await made.aclose()
            raise exc
        entry.asked_at = self._clock()
        return entry

    async def _settle(self, caller: Caller, me: Me | None, known: bool) -> None:
        if self._trouble is not None:
            logger.info("mailbox-service answers again")
            self._trouble = None
        operations = operations_of(me) if me is not None else None
        caller.asked_at = self._clock()
        caller.token_valid = "yes"
        caller.operations = frozenset(operations or ())
        if me is not None:
            caller.user_id = me.user_id
            if me.connection is not None:
                caller.app_id = me.connection.app_id
        self._addresses(caller, me)
        before = caller.shown
        caller.shown = self._offer(operations)
        if known and caller.shown != before and self._changed is not None:
            await self._changed(caller, before)

    @staticmethod
    def _addresses(caller: Caller, me: Me | None) -> None:
        """Where a tool may fetch a file to attach from for ``caller``, as
        ``me`` names it, none where the service said nothing. An address
        this server does not take is left out and counted, once while the
        count stays, and never named."""
        named = addresses_of(me) if me is not None else Named()
        if named.left_out and named.left_out != caller.left_out:
            logger.warning(
                "left out %d of the addresses to fetch a file from%s: they "
                "break a rule this server compares a URL by",
                named.left_out,
                of(caller),
            )
        caller.addresses = named.addresses
        caller.left_out = named.left_out

    async def _add(self, key: str, made: MailboxClient) -> Caller:
        """A new caller of ``key``. Those idle ``IDLE`` seconds are
        forgotten first, then the one idle longest at the bound, but for
        one whose request still runs while another is idle."""
        now = self._clock()
        for old, caller in list(self._known.items()):
            asked = caller.asked_at
            if not caller.busy and asked is not None and now - asked >= IDLE:
                await self._forget(old)
        while len(self._known) >= MOST_CALLERS:
            idle = (k for k, c in self._known.items() if not c.busy)
            await self._forget(next(idle, next(iter(self._known))))
        caller = Caller(client=made)
        self._known[key] = caller
        self._keys[caller.id] = key
        return caller

    async def _forget(self, key: str) -> None:
        caller = self._known.pop(key, None)
        if caller is None:
            return
        self._keys.pop(caller.id, None)
        if caller.client is not None:
            await caller.client.aclose()
            caller.client = None

    def _remember_refused(self, key: str) -> None:
        self._refused[key] = self._clock() + REFUSED_FOR
        self._refused.move_to_end(key)
        while len(self._refused) > MOST_REFUSED:
            self._refused.popitem(last=False)

    @staticmethod
    def _no_client() -> MailboxClient:
        raise RuntimeError("a caller asked for again keeps its client")
