"""Sessions of the configuration UI (CONCEPT 1, 7.5).

A person signs in with a user name and a password. The session lives on
the server: the cookie carries only a random id, the session the id of its
user and when that user's password and second factor were set. Every
request loads the user anew, so a disabled user, changed rights, a changed
password or factor take effect at once. A restart signs everyone out.
A session ends after some hours without a request, and after a day
whatever it did. A user holds a few at most: a new one ends the oldest.

A user with a second factor gets no session for the password alone, but a
pending sign-in with a cookie of its own. It reaches the code page and
nothing else, and ends after a few minutes or a few wrong codes
(docs/mailbox-service/AUTHENTICATION.md 4).

Forms carry a CSRF token of the session, checked on every request that
changes something. The cookie is ``HttpOnly`` and ``SameSite=Strict`` too.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Generic, TypeVar

from fastapi import Request

# Named apart from a secret of its own.
from benethos_mailbox_common.values import secret as secret_values

from ...common.clock import utc_now
from ...common.settable import Settable, value_now
from ...domain.auth import CODE_TRIES, PENDING, SignedIn
from ...domain.rights import Access
from ...errors import MailboxServiceError, StorageError
from ..limits import signed_in
from ..services import get_auth
from ..state import app_sessions
from ..urls import client_address

COOKIE = "mailbox_ui_session"
# The sign-in page's notice for a session the browser named, but ended.
NOTICE_ENDED = "ended"
PATH = "/ui"
CSRF_FIELD = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
# Set by a part of a page that reloads itself (docs/mailbox-service/ui/pages.md 5).
# Such a request does not count as use: an open tab does not keep its
# session alive. A caller who sets it by hand only shortens its session.
RELOAD_HEADER = "X-Mailbox-Reload"
IDLE = timedelta(hours=8)
# How long a session lives at most, used or not.
MAX_AGE = timedelta(hours=24)
# Sessions of one user at most. A new one ends the oldest.
PER_USER = 10
# How long something shown once waits for the page that shows it.
SHOWN_ONCE = timedelta(minutes=5)
# Where a password set by someone else is changed. Until then the session
# reaches this page and signing out, nothing else.
PASSWORD_PAGE = f"{PATH}/password"
_WHILE_CHANGING = {PASSWORD_PAGE, f"{PATH}/logout"}


@dataclass(frozen=True)
class PendingTotp:
    """A secret shown for a new TOTP device, not confirmed yet. Never
    stored before its first code."""

    name: str
    secret: bytes
    until: datetime


@dataclass(frozen=True)
class PendingPasskey:
    """A passkey being made, not stored yet: its name, the options for
    the browser and the challenge they carry."""

    name: str
    options: str
    challenge: str
    until: datetime


@dataclass(frozen=True, slots=True)
class Left:
    """What a form leaves for the page that follows it: ``message``, what
    it did, or ``error``, why it was refused. With an error also the id of
    the ``dialog`` to open again, the method of the second factor that
    came ``first``, the name of the ``field`` the error belongs to, and
    what was ``typed``, by the name of its field, never a secret."""

    message: str | None = None
    error: str | None = None
    # The recovery codes left after a sign-in with one, for its first page.
    codes_left: int | None = None
    dialog: str | None = None
    first: str | None = None
    typed: Mapping[str, str] = field(default_factory=dict)
    field: str | None = None


T = TypeVar("T")


@dataclass(frozen=True)
class Kept(Generic[T]):
    """Something shown on the next page only, until a time."""

    value: T
    until: datetime


@dataclass
class UiSession:
    user_id: str
    # When the user's password was set: the session ends once it changes.
    stamp: datetime
    must_change: bool
    csrf: str
    last_seen: datetime
    created: datetime
    # The sign-in before this session's, shown on the overview.
    previous_sign_in: datetime | None = None
    # Which devices of a second factor the user had at the sign-in, None
    # without one: the session ends once a device is added or removed.
    factor: str | None = None
    # A TOTP device being added in this session.
    totp: PendingTotp | None = None
    # A passkey being added in this session.
    passkey: PendingPasskey | None = None
    # The challenge of the last page that offered a passkey in place of a
    # code. Taken by the next form that answers it, once.
    challenge: str | None = None
    # Shown on the next page only, e.g. a new token: kept here, never in a
    # URL, and gone once shown or once its time ran out.
    once: dict[str, Kept[str]] = field(default_factory=dict)
    # What the last form left for the next page.
    left: Kept[Left] | None = None
    # The page asked for at the sign-in, kept while a password set by
    # someone else is changed first, and gone once it is.
    after_change: str | None = None


@dataclass
class PendingSignIn:
    """The password was right, the code of the second factor is next."""

    user_id: str
    # Where to go once signed in.
    next: str
    csrf: str
    until: datetime
    # The stamp of the password that was checked.
    stamp: datetime
    tries_left: int = CODE_TRIES
    # The challenge the code page offered for a passkey, once.
    challenge: str | None = None


@dataclass(frozen=True, slots=True)
class Opened:
    """A new session, and how many of its user's oldest it ended."""

    id: str
    ended: int


class SignInRequiredError(Exception):
    """No valid session: the page answers with the sign-in page."""


class PasswordChangeRequiredError(Exception):
    """The password was set by someone else: it is changed first."""


class SessionStore:
    """The sessions of the UI, in memory. Its four numbers are read when
    they are used: ``idle`` and ``max_age`` at each check, so a shorter
    time ends an older session at its next request, ``per_user`` when a
    session is made, and ``shown_once`` when a secret is kept, which
    keeps the end it was given."""

    def __init__(
        self,
        clock: Callable[[], datetime] = utc_now,
        idle: Settable[timedelta] = IDLE,
        max_age: Settable[timedelta] = MAX_AGE,
        per_user: Settable[int] = PER_USER,
        shown_once: Settable[timedelta] = SHOWN_ONCE,
    ) -> None:
        self._sessions: dict[str, UiSession] = {}
        self._pending: dict[str, PendingSignIn] = {}
        self._clock = clock
        self._idle = idle
        self._max_age = max_age
        self._per_user = per_user
        self._shown_once = shown_once

    @property
    def idle(self) -> timedelta:
        """How long a session lives without a request."""
        return value_now(self._idle)

    @property
    def max_age(self) -> timedelta:
        """How long a session lives at most, used or not."""
        return value_now(self._max_age)

    @property
    def per_user(self) -> int:
        """How many sessions a user holds at most."""
        return value_now(self._per_user)

    def create(self, signed: SignedIn, after_change: str | None = None) -> Opened:
        """A new session, with an id of its own: one the browser held
        before signing in is never taken over. The user's oldest sessions
        end, so it holds no more than its limit."""
        now = self._clock()
        # Sessions nobody came back to would stay for the life of the
        # process, and what the others kept to show once until their
        # next page. Each sign-in sweeps both.
        for stale in [s for s, v in self._sessions.items() if not self._alive(v, now)]:
            del self._sessions[stale]
        for kept in self._sessions.values():
            _forget_shown(kept, now)
        own = sorted(
            (v.created, s)
            for s, v in self._sessions.items()
            if v.user_id == signed.user_id
        )
        ended = own[: max(0, len(own) - self.per_user + 1)]
        for _, oldest in ended:
            del self._sessions[oldest]
        session_id = secret_values.token()
        self._sessions[session_id] = UiSession(
            user_id=signed.user_id,
            stamp=signed.stamp,
            must_change=signed.must_change,
            csrf=secret_values.token(),
            last_seen=now,
            created=now,
            previous_sign_in=signed.previous,
            factor=signed.factor,
            after_change=after_change,
        )
        if signed.codes_left is not None:
            left = Left(codes_left=signed.codes_left)
            self.keep_left(self._sessions[session_id], left)
        return Opened(session_id, len(ended))

    def _alive(self, session: UiSession, now: datetime) -> bool:
        """Not idle too long, and not older than the longest a session
        lives."""
        return (
            now - session.last_seen <= self.idle
            and now - session.created <= self.max_age
        )

    def keep_once(self, session: UiSession, key: str, value: str) -> None:
        """``value`` for the next page that asks for ``key``, for a few
        minutes at most."""
        session.once[key] = Kept(value, self._clock() + value_now(self._shown_once))

    def take_once(self, session: UiSession, key: str) -> str | None:
        """What ``keep_once`` kept under ``key``, once, unless its time
        ran out. Whatever ran out goes too."""
        _forget_shown(session, self._clock())
        kept = session.once.pop(key, None)
        return kept.value if kept is not None else None

    def keep_left(self, session: UiSession, left: Left) -> None:
        """What a form leaves for the next page, for as long as
        ``keep_once``. The last form's counts."""
        session.left = Kept(left, self._clock() + value_now(self._shown_once))

    def take_left(self, session: UiSession) -> Left | None:
        """What ``keep_left`` kept, once, unless its time ran out."""
        _forget_shown(session, self._clock())
        kept, session.left = session.left, None
        return kept.value if kept is not None else None

    def begin_pending(self, signed: SignedIn, next: str) -> str:
        """A pending sign-in after the password, with an id of its own for
        its cookie."""
        now = self._clock()
        for gone in [p for p, v in self._pending.items() if v.until <= now]:
            del self._pending[gone]
        pending_id = secret_values.token()
        self._pending[pending_id] = PendingSignIn(
            signed.user_id,
            next,
            csrf=secret_values.token(),
            until=now + PENDING,
            stamp=signed.stamp,
        )
        return pending_id

    def pending(self, pending_id: str | None) -> PendingSignIn | None:
        """The pending sign-in, unless it is unknown or ran out."""
        found = self._pending.get(pending_id) if pending_id else None
        if found is None or found.until <= self._clock():
            self.drop_pending(pending_id)
            return None
        return found

    def missed(self, pending_id: str) -> bool:
        """One wrong code. False once no try is left: then it is gone."""
        found = self._pending.get(pending_id)
        if found is None:
            return False
        found.tries_left -= 1
        if found.tries_left <= 0:
            self.drop_pending(pending_id)
            return False
        return True

    def drop_pending(self, pending_id: str | None) -> None:
        if pending_id:
            self._pending.pop(pending_id, None)

    def known(self, session_id: str | None) -> bool:
        """Whether the session exists and is not idle too long. Unlike
        ``get``, the look does not count as the session being used."""
        session = self._sessions.get(session_id) if session_id else None
        return session is not None and self._alive(session, self._clock())

    def get(self, session_id: str | None, *, used: bool = True) -> UiSession | None:
        """The session, unless it is unknown, was idle too long or is
        older than the longest a session lives. ``used`` counts the look
        as use, which keeps the session from running idle."""
        if not session_id:
            return None
        session = self._sessions.get(session_id)
        now = self._clock()
        if session is None or not self._alive(session, now):
            self._sessions.pop(session_id, None)
            return None
        _forget_shown(session, now)
        if used:
            session.last_seen = now
        return session

    def drop(self, session_id: str | None) -> None:
        if session_id:
            self._sessions.pop(session_id, None)

    def __len__(self) -> int:
        """How many sessions it holds, idle ones not yet swept among them."""
        return len(self._sessions)


def _forget_shown(session: UiSession, now: datetime) -> None:
    """Drops what the session kept to show once and whose time ran out."""
    for gone in [k for k, kept in session.once.items() if kept.until <= now]:
        del session.once[gone]
    if session.left is not None and session.left.until <= now:
        session.left = None


def store_of(request: Request) -> SessionStore:
    return app_sessions(request.app)


def carries_session(request: Request) -> bool:
    """Whether the request comes with a session of the UI that is known."""
    return store_of(request).known(request.cookies.get(COOKIE))


@dataclass(frozen=True)
class Current:
    """A page request's session and who it belongs to."""

    session: UiSession
    access: Access


# Where ``current`` keeps what it found, for the rest of the request.
_FOUND = "ui_current"


def current(request: Request) -> Current:
    """The session and who it belongs to, or ``SignInRequiredError``. While its
    password must be changed, ``PasswordChangeRequiredError`` on any other page.
    The first call of a request counts it against the session's limit."""
    session_id = request.cookies.get(COOKIE)
    session = store_of(request).get(session_id, used=not is_reload(request))
    if session_id is None or session is None:
        raise SignInRequiredError
    auth = get_auth(request)
    try:
        access = auth.session_access(
            session.user_id,
            session.stamp,
            factor=session.factor,
            source=client_address(request),
        )
    except StorageError:
        # The database failed, not the session: the error page says so,
        # and the session stays.
        raise
    except MailboxServiceError:
        # Gone, disabled, or its password changed since the sign-in.
        store_of(request).drop(request.cookies.get(COOKIE))
        raise SignInRequiredError from None
    if found_for(request) is None:
        signed_in(request, f"session:{session_id}", access)
    found = Current(session, access)
    setattr(request.state, _FOUND, found)
    if session.must_change and request.url.path not in _WHILE_CHANGING:
        raise PasswordChangeRequiredError
    return found


def is_reload(request: Request) -> bool:
    """Whether a part of a page asks for its state again by itself."""
    return request.headers.get(RELOAD_HEADER) == "1"


def found_for(request: Request) -> Current | None:
    """What ``current`` found for this request. None before it ran, or
    when the request has no session."""
    found = getattr(request.state, _FOUND, None)
    return found if isinstance(found, Current) else None


def show_once(request: Request, key: str, value: str) -> None:
    """Keep ``value`` for the next page that asks for ``key``."""
    store_of(request).keep_once(session_of(request), key, value)


def take_once(request: Request, key: str) -> str | None:
    """What ``show_once`` kept under ``key``, once."""
    return store_of(request).take_once(session_of(request), key)


# Where ``leave_here`` keeps what a refused form left for its own page.
_LEFT = "ui_left"


def leave_here(request: Request, left: Left) -> None:
    """Keep ``left`` for the page this request answers with."""
    setattr(request.state, _LEFT, left)


def leave_next(request: Request, left: Left) -> None:
    """Keep ``left`` in the session for its next page."""
    store_of(request).keep_left(session_of(request), left)


def take_left(request: Request) -> Left:
    """What a form left for this page, once: the one of this request, else
    the one before it."""
    found = found_for(request)
    before = store_of(request).take_left(found.session) if found is not None else None
    here = getattr(request.state, _LEFT, None)
    return here if isinstance(here, Left) else (before or Left())


def session_of(request: Request) -> UiSession:
    """The session ``current`` found for this request, else looked up."""
    return (found_for(request) or current(request)).session


def csrf_ok(session: UiSession, presented: str | None) -> bool:
    return presented is not None and secret_values.same(presented, session.csrf)


def pending_totp(session: UiSession) -> PendingTotp | None:
    """The TOTP device being added in the session. One whose time ran out
    is dropped."""
    if session.totp is not None and session.totp.until <= utc_now():
        session.totp = None
    return session.totp


def pending_passkey(session: UiSession) -> PendingPasskey | None:
    """The passkey being added in the session. One whose time ran out is
    dropped."""
    if session.passkey is not None and session.passkey.until <= utc_now():
        session.passkey = None
    return session.passkey
