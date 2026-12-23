"""The limits of the web layer, for both front ends (docs/mailbox-service/LOGGING.md
5.9).

A request whose body is larger than ``MAX_BODY`` is refused with ``413``
before the service reads it all: when its ``Content-Length`` says so,
at once, and when it comes in chunks, as soon as it grows past the limit.
A step of a sign-in may bring ``MAX_SIGN_IN_BODY``: anyone can send one.

Requests are limited as tokens per minute with a burst of half as many.
A signed-in caller counts per API token or per UI session, where its
credential is checked: ``signed_in``. Any other request counts per client
address, in ``RequestLimit``: before the app sees it where it claims no
credential, else when its answer starts, unless ``signed_in`` counted
it. A wrong credential is slowed down by the sign-in throttle of the
domain as well. A refused request answers ``429`` with ``Retry-After``.
The state is in memory and per process. The numbers are read at each
request: a changed number drops the buckets of its kind, and each
caller gets a bucket of the new number at its next request.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from benethos_mailbox_common.values import sizes

from ..common import mail_sizes
from ..common.ratelimit import Clock, TokenBucket
from ..common.settable import Settable, value_now
from ..domain.activity import ActivityLog, Actor, someone
from ..domain.activity import http as said
from ..domain.rights import Access
from ..domain.settings import LiveSettings
from ..errors import RateLimitedError
from .state import app_limits, app_services
from .urls import client_address, logged_path, refuse_nul

# A request body that carries the largest mail the service sends.
MAX_BODY = mail_sizes.MESSAGE_BYTES
# One that carries a name, a password, a code or a passkey's answer, and
# all that is read of a form before its session is known.
MAX_SIGN_IN_BODY = 64 * 1024


class BodyLimit:
    """ASGI middleware. The body is counted where the app reads it, so the
    refusal is an ``HTTPException`` that the front end of the request
    answers in its own way."""

    def __init__(self, app: ASGIApp, unknown: Callable[[Request], bool]) -> None:
        """``unknown``: whether nobody is known to send a request whose
        body is read all the same, such as a step of a sign-in."""
        self._app = app
        self._limit = MAX_BODY
        self._unknown = unknown

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        declared = _content_length(scope)
        limit = MAX_SIGN_IN_BODY if self._unknown(Request(scope)) else self._limit
        received = 0

        async def limited() -> Message:
            nonlocal received
            if declared is not None and declared > limit:
                raise self._too_large(scope, limit)
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise self._too_large(scope, limit)
            return message

        await self._app(scope, limited, send)

    def _too_large(self, scope: Scope, limit: int) -> HTTPException:
        """The refusal, logged here: the domain never sees the request."""
        client = scope.get("client")
        self._activity(scope).record(
            said.BodyTooLarge(
                by=someone(client[0] if client else None),
                path=logged_path(scope.get("path", "")),
                limit=limit,
            )
        )
        return HTTPException(413, f"the request is larger than {_named(limit)}")

    @staticmethod
    def _activity(scope: Scope) -> ActivityLog:
        return _activity(scope)


def _named(limit: int) -> str:
    """``limit`` as a message names it."""
    if limit < sizes.MIB:
        return f"{limit // 1024} KiB"
    return sizes.megabytes(limit)


def _content_length(scope: Scope) -> int | None:
    for name, value in scope["headers"]:
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None


# How many callers are remembered at most. The one idle longest is
# forgotten first, so spoofed addresses cannot grow the memory.
MAX_CALLERS = 10_000
# Answered without a limit: a health check must not fail for others.
UNLIMITED = frozenset({"/health"})


@dataclass(frozen=True)
class Refusal:
    """A request refused: when the next one would pass, and whether the
    caller was refused for the first time since it kept within the limit,
    long enough for its burst to be whole again."""

    seconds: int
    first: bool


class Buckets:
    """A token bucket per caller, ``per_minute`` requests a minute with a
    burst of half as many. 0 lets everything through. ``per_minute`` is
    read at each request: when it changed, every bucket is dropped, the
    callers refused under the old number with them."""

    def __init__(
        self,
        per_minute: Settable[int],
        clock: Clock = time.monotonic,
        max_callers: int = MAX_CALLERS,
    ) -> None:
        self._per_minute = per_minute
        # The number the buckets were made with.
        self._made_with = value_now(per_minute)
        self._clock = clock
        self._max_callers = max_callers
        self._buckets: OrderedDict[str, TokenBucket] = OrderedDict()
        # The callers refused since their bucket was last full.
        self._refused: set[str] = set()
        # A page may be answered in a worker thread.
        self._lock = threading.Lock()

    @property
    def per_minute(self) -> int:
        """The number that applies now."""
        return value_now(self._per_minute)

    def take(self, caller: str) -> Refusal | None:
        """One request of ``caller``. None when it may pass."""
        per_minute = self.per_minute
        if not per_minute:
            return None
        with self._lock:
            if per_minute != self._made_with:
                self._buckets.clear()
                self._refused.clear()
                self._made_with = per_minute
            return self._take(caller, per_minute)

    def _take(self, caller: str, per_minute: int) -> Refusal | None:
        bucket = self._buckets.get(caller)
        if bucket is None:
            burst = max(1, per_minute // 2)
            bucket = TokenBucket(per_minute, burst, clock=self._clock)
            self._buckets[caller] = bucket
            while len(self._buckets) > self._max_callers:
                gone, _ = self._buckets.popitem(last=False)
                self._refused.discard(gone)
        self._buckets.move_to_end(caller)
        rested = bucket.full()
        wait = bucket.take()
        if not wait:
            # One that goes on above its rate passes a request with each
            # token too: the limit engaged once, and is told once.
            if rested:
                self._refused.discard(caller)
            return None
        first = caller not in self._refused
        self._refused.add(caller)
        return Refusal(max(1, math.ceil(wait)), first)


# How many more files of a page an address may load than requests it may
# make without a credential: a page loads several.
FILES_FACTOR = 4


class RequestLimits:
    """The buckets of one app: signed-in callers, client addresses, and
    the files of a page each client address loads without a session."""

    def __init__(
        self,
        signed_in: Settable[int],
        anonymous: Settable[int],
        clock: Clock = time.monotonic,
    ) -> None:
        self.signed_in = Buckets(signed_in, clock)
        self.anonymous = Buckets(anonymous, clock)
        self.files = Buckets(lambda: value_now(anonymous) * FILES_FACTOR, clock)

    @classmethod
    def of(cls, live: LiveSettings) -> RequestLimits:
        """The limits as the settings that apply name them. A request
        reads them before it holds a state of the settings, so each
        reads the newest."""
        return cls(
            lambda: live.current().rate_limit_per_minute,
            lambda: live.current().rate_limit_anonymous_per_minute,
        )


class Credential(Enum):
    """What a request carries, as far as ``RequestLimit`` can tell before
    the app sees it."""

    # Counted against the address at once.
    NONE = "none"
    # A credential the app checks, such as any Authorization header:
    # counted against the address when the answer starts, unless the
    # check counted it as signed in.
    CLAIMED = "claimed"
    # One the service knows already, such as a session of the UI: left
    # to the app.
    KNOWN = "known"
    # None, for a file a page loads: counted against the files of the
    # address at once.
    FILE = "file"


# Where ``signed_in`` notes a request it counted, in the request's state.
_COUNTED = "mailbox_counted"


def signed_in(request: Request, caller: str, access: Access) -> None:
    """Count a request of a signed-in caller: ``caller`` names its API
    token or UI session. Raises ``RateLimitedError`` when none is left.

    Every signed-in request of both front ends passes here once, before
    its route: a NUL in its address is refused here for all of them."""
    limits = _limits(request.scope)
    request.scope.setdefault("state", {})[_COUNTED] = True
    _take(request.scope, limits.signed_in, caller, Actor.of(access))
    refuse_nul(request)


class RequestLimit:
    """ASGI middleware: the limit per client address, for every request
    no signed-in caller counted. ``credential`` tells what a request
    carries. ``refuse`` answers a refusal as the front end of the request
    does."""

    def __init__(
        self,
        app: ASGIApp,
        credential: Callable[[Request], Credential],
        refuse: Callable[[Request, RateLimitedError], Response],
    ) -> None:
        self._app = app
        self._credential = credential
        self._refuse = refuse

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in UNLIMITED:
            await self._app(scope, receive, send)
            return
        # Made here, so that the app's request shares it.
        state = scope.setdefault("state", {})
        request = Request(scope)
        carried = self._credential(request)
        if carried in (Credential.NONE, Credential.FILE):
            try:
                self._count(request, file=carried is Credential.FILE)
            except RateLimitedError as exc:
                await self._refuse(request, exc)(scope, receive, send)
                return
        if carried is not Credential.CLAIMED:
            await self._app(scope, receive, send)
            return
        refused = False

        async def counted(message: Message) -> None:
            nonlocal refused
            if message["type"] == "http.response.start" and not state.get(_COUNTED):
                try:
                    self._count(request)
                except RateLimitedError as exc:
                    refused = True
                    await self._refuse(request, exc)(scope, receive, send)
            if not refused:
                await send(message)

        await self._app(scope, receive, counted)

    @staticmethod
    def _count(request: Request, *, file: bool = False) -> None:
        address = client_address(request)
        limits = _limits(request.scope)
        buckets = limits.files if file else limits.anonymous
        _take(request.scope, buckets, address, someone(address))


def _take(scope: Scope, buckets: Buckets, caller: str, by: Actor) -> None:
    refusal = buckets.take(caller)
    if refusal is None:
        return
    if refusal.first:
        _activity(scope).record(
            said.RequestsLimited(
                by=by,
                path=logged_path(scope.get("path", "")),
                per_minute=buckets.per_minute,
                seconds=refusal.seconds,
            )
        )
    raise RateLimitedError(
        f"too many requests, try again in {refusal.seconds} seconds",
        retry_after=refusal.seconds,
    )


def _limits(scope: Scope) -> RequestLimits:
    return app_limits(scope["app"])


def _activity(scope: Scope) -> ActivityLog:
    return app_services(scope["app"]).activity
