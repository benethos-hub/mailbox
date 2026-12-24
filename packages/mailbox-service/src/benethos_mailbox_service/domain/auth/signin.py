"""What a sign-in to the UI answers: who signed in (``SignedIn``), and
how a user signs in (``SignInState``), and why one is refused
(``refusal_of``). The steps are ``AuthService``'s.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ...common.names import name_folded
from ...data.models import User

MAX_NAME = 200


@dataclass(frozen=True, slots=True)
class SignInState:
    """How a user signs in to the UI, never the password itself."""

    has_password: bool
    # Set by someone else, or a one-time password: changed at the next
    # sign-in. False without a password.
    must_change: bool
    last_sign_in_at: datetime | None
    # The second factor is asked after the password.
    second_factor: bool = False


@dataclass(frozen=True, slots=True)
class SignedIn:
    """Who signed in with a password, for a session of the UI."""

    user_id: str
    # The password was set by someone else: it must be changed first.
    must_change: bool
    # When the password was set. The session keeps it and ends once the
    # password changes.
    stamp: datetime
    # The sign-in before this one, to show the user.
    previous: datetime | None = None
    # The password was right, the code of the second factor comes next:
    # no session yet, a pending sign-in.
    needs_code: bool = False
    # Which devices of a second factor the user has, None without one. The
    # session keeps it and ends once a device is added or removed.
    factor: str | None = None
    # The recovery codes left after a sign-in with one, to tell the user.
    # None for every other sign-in.
    codes_left: int | None = None


def refusal_of(user: User | None, matched: bool, has_password: bool) -> str | None:
    """Why a sign-in of a known user fails, for the log. None when it
    passes."""
    if user is None:
        return None
    if user.disabled:
        return "the user is disabled"
    if not user.ui_sign_in:
        return "an API user"
    if not has_password:
        return "the user has no password"
    if not matched:
        return "a wrong password"
    return None


def name_key(name: str) -> str:
    """A name as the throttle counts it: ``name_folded``, and not longer
    than a name can be."""
    return name_folded(name.strip()[:MAX_NAME])
