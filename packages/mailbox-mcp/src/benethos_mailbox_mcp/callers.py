"""Who a tool runs for: the caller, with the REST client of its token,
the tools it is offered and what the service said of that token.

The server keeps what holds for the whole instance apart, in
``instance``: its transport, its start, where files may be attached
from, and the service as it last saw it. Everything that holds for one
token is a caller's.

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
import secrets
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import anyio

from benethos_mailbox_common.values import secret

from . import __version__
from .client import ConnectAs, MailboxClient
from .errors import MailboxError, forbidden, missing_right, reason, refused_token
from .models import Me

logger = logging.getLogger(__name__)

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
# Where the door puts the caller of an HTTP request, in its ASGI scope.
IN_SCOPE = "benethos_mailbox_mcp.caller"
# How an API token of the service begins, TOKEN_PREFIX of its
# domain/auth/tokens.py. Any other bearer is the token of a connected
# app (docs/mailbox-service/concept/connect.md).
API_TOKEN_PREFIX = "mbx_"


@dataclass(slots=True, eq=False)
class Caller:
    """One token and what the server knows of it while it runs.

    ``id`` is random and names the caller in the server's own records,
    never the token. ``client`` calls the REST API with the token.
    ``shown`` names the tools it is offered, in the order of ``TOOLS``.
    ``token_valid`` reads yes, no or unknown, as ``server_status`` tells
    it. ``user_id`` and ``operations`` are what ``/v1/me`` answered in
    pass-through and the way oauth, ``app_id`` the connected app it named
    in the way oauth. ``refused`` holds once the
    service refused the token, ``trouble`` the reason last logged for a
    service that could not be asked, ``asked_at`` when it was last
    asked what the token may do, and ``busy`` the requests it is served
    now."""

    id: str = field(default_factory=lambda: secrets.token_hex(8))
    client: MailboxClient | None = None
    shown: tuple[str, ...] = ()
    token_valid: str = "unknown"
    user_id: str | None = None
    app_id: str | None = None
    operations: frozenset[str] = frozenset()
    refused: bool = False
    trouble: str | None = None
    asked_at: float | None = None
    busy: int = 0

    @property
    def subject(self) -> str:
        """Who the MCP library ties a session to, and whose sessions learn
        that the tool list changed. Of a connected app: its user and app,
        so the token the app gets on renewal goes on in the session the
        last one opened. Else the random ``id``, one per token."""
        if self.user_id is None or self.app_id is None:
            return self.id
        return secret.digest(f"{self.user_id}\n{self.app_id}")


def operations_of(me: Me) -> set[str]:
    """Every operation ``me`` may call on at least one account."""
    found = set(me.operations)
    for account in me.accounts:
        found.update(account.operations)
    return found


def of(caller: Caller | None) -> str:
    """Who ``caller`` is in a line of the log: its user in pass-through,
    its user and app in the way oauth, nothing in the fixed way, whose
    lines read as they always did. Never its token, nor a digest."""
    if caller is None or not caller.user_id:
        return ""
    if caller.app_id is None:
        return f" for user {caller.user_id}"
    return f" for user {caller.user_id} through app {caller.app_id}"


# The caller of the request served now, in pass-through and the way oauth.
_serving: ContextVar[Caller | None] = ContextVar("serving", default=None)


@contextmanager
def serving(caller: Caller | None) -> Iterator[None]:
    """``caller`` for the request handled inside. None leaves the one
    around it."""
    if caller is None:
        yield
        return
    token = _serving.set(caller)
    caller.busy += 1
    try:
        yield
    finally:
        caller.busy -= 1
        _serving.reset(token)


def serving_now() -> Caller | None:
    """The caller of the request handled now, if a door named one."""
    return _serving.get()


@dataclass(frozen=True, slots=True)
class Way:
    """Which tokens let a caller in. Without ``resource`` the way is
    pass-through: an API token, never the token of a connected app. With
    it the way is oauth: the token of a connection whose addresses hold
    ``resource``, so a token made for another instance in front of the
    same service is not taken here."""

    resource: str | None = None

    @property
    def oauth(self) -> bool:
        return self.resource is not None

    def refuses(self, me: Me | None, api_token: bool) -> str | None:
        """Why the token /v1/me answered ``me`` for is not let in, or
        None. ``api_token`` holds for an API token of the service."""
        connection = me.connection if me is not None else None
        if self.resource is None:
            if connection is None:
                return None
            return "the token of a connected app, in pass-through"
        if connection is None:
            if api_token:
                return "an API token, in the way oauth"
            return "the service named no connection for it"
        wanted = comparable(self.resource)
        if wanted not in {comparable(held) for held in connection.resources}:
            return "the token of a connection made for another address"
        return None


# The port a scheme goes to when its address names none.
_DEFAULT_PORTS = {"http": 80, "https": 443}


def comparable(address: str) -> str:
    """``address`` as two addresses of one resource compare: scheme and
    host in lower case, the host in ASCII, without the scheme's default
    port and a slash at the end, path and query as written. Unchanged
    when it cannot be taken apart. A copy of the service's
    ``_comparable`` in ``domain/connect/rules.py``, which the service
    matches the address an app asked for with, and which drops the
    default port here as well, since the document of the protected
    resource leaves it out."""
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        return address
    host = parts.hostname
    if host is None:
        return address
    host = _in_ascii(host.rstrip("."))
    if ":" in host:
        host = f"[{host}]"
    scheme = parts.scheme.lower()
    shown = "" if port is None or port == _DEFAULT_PORTS.get(scheme) else f":{port}"
    query = f"?{parts.query}" if parts.query else ""
    return f"{scheme}://{host}{shown}{parts.path.rstrip('/')}{query}"


def _in_ascii(host: str) -> str:
    """``host`` in ASCII, or as it is written when the codec cannot write
    it, such as an address with a colon or an empty label."""
    try:
        return host.encode("idna").decode("ascii")
    except UnicodeError:
        return host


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
    let in by the door, ``transport.caller_door``. ``connect`` makes the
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
        before = caller.shown
        caller.shown = self._offer(operations)
        if known and caller.shown != before and self._changed is not None:
            await self._changed(caller, before)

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
