"""Sign-in and sessions, and the brakes on failed sign-ins
(docs/mailbox-service/LOGGING.md 5.2, 5.9)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar

from ....data.models import ActivityOutcome, User
from ..base import Activity, user


@dataclass(frozen=True, kw_only=True)
class UiSignIn(Activity):
    """``device``: whose code of the second factor it came with, or which
    passkey signed."""

    name: ClassVar[str] = "signed_in"
    audited: ClassVar[bool] = True

    device: str | None = None
    passkey: bool = False

    def says(self) -> str:
        if self.device is not None and self.passkey:
            return f"signed in to the UI with the passkey {self.device}"
        if self.device is not None:
            return f"signed in to the UI with a code of {self.device}"
        return "signed in to the UI"


@dataclass(frozen=True, kw_only=True)
class UiSignInFailed(Activity):
    """``user`` only when the name typed is a user's: a password typed
    into the name field must not reach the log."""

    name: ClassVar[str] = "sign_in_failed"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    user: User | None
    reason: str

    def says(self) -> str:
        who = user(self.user) if self.user is not None else "an unknown name"
        return f"failed to sign in to the UI as {who}"

    def why(self) -> str:
        return self.reason

    def touched(self) -> str | None:
        return self.user.id if self.user else None


@dataclass(frozen=True, kw_only=True)
class SessionEvicted(Activity):
    """A sign-in ended the oldest sessions of its user in the UI, which
    holds a few at most. Many in a row may be a stolen password."""

    name: ClassVar[str] = "session_evicted"
    audited: ClassVar[bool] = True
    level: ClassVar[int] = logging.WARNING

    ended: int
    limit: int

    def says(self) -> str:
        if self.ended == 1:
            return "signed in to the UI, which ended its oldest session"
        return f"signed in to the UI, which ended its {self.ended} oldest sessions"

    def why(self) -> str:
        return f"at most {self.limit} at once"

    def touched(self) -> str | None:
        return self.by.user_id


@dataclass(frozen=True, kw_only=True)
class SignedOut(Activity):
    name: ClassVar[str] = "signed_out"

    def says(self) -> str:
        return "signed out of the UI"


@dataclass(frozen=True, kw_only=True)
class CodeFailed(Activity):
    """A wrong code of the second factor after the right password. The
    actor is not signed in yet, ``user`` is whose code it was meant to
    be."""

    name: ClassVar[str] = "code_failed"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    user: User

    def says(self) -> str:
        return f"typed a wrong code to sign in to the UI as {user(self.user)}"

    def touched(self) -> str | None:
        return self.user.id


@dataclass(frozen=True, kw_only=True)
class RecoveryCodeUsed(Activity):
    """A recovery code instead of the app: the app is gone or out of
    reach."""

    name: ClassVar[str] = "recovery_code_used"
    audited: ClassVar[bool] = True
    level: ClassVar[int] = logging.WARNING

    left: int

    def says(self) -> str:
        return f"signed in with a recovery code, {self.left} left"

    def touched(self) -> str | None:
        return self.by.user_id


@dataclass(frozen=True, kw_only=True)
class ConfirmFailed(Activity):
    """A wrong password, or code, typed again before a step that hands
    out or takes away much."""

    name: ClassVar[str] = "confirm_failed"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    what: str = "password"

    def says(self) -> str:
        return f"typed a wrong {self.what} to confirm a step"


@dataclass(frozen=True, kw_only=True)
class TokenRefused(Activity):
    """A token the service knows, but no longer takes. One it does not
    know at all counts against the sign-in throttle alone."""

    name: ClassVar[str] = "token_refused"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    token_id: str
    token_name: str
    user_id: str
    reason: str

    def says(self) -> str:
        return f"presented token {self.token_name} ({self.token_id}) of {self.user_id}"

    def why(self) -> str:
        return self.reason

    def touched(self) -> str | None:
        return self.token_id


@dataclass(frozen=True, kw_only=True)
class ConnectionRefused(Activity):
    """The token of a connected app, not taken (CONCEPT 7.9). ``reason``
    in fixed words, the app and its user where the authorization server
    named them. Neither the token nor its digest."""

    name: ClassVar[str] = "connection_refused"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    app_id: str | None
    user_id: str | None
    reason: str

    def says(self) -> str:
        app = f" of app {self.app_id}" if self.app_id else ""
        of = f" for {self.user_id}" if self.user_id else ""
        return f"presented the token of a connection{app}{of}"

    def why(self) -> str:
        return self.reason

    def touched(self) -> str | None:
        return self.app_id


@dataclass(frozen=True, kw_only=True)
class SourceLockedOut(Activity):
    """Too many failed sign-ins from one client address. ``by`` is that
    address."""

    name: ClassVar[str] = "locked_out"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    minutes: int

    def says(self) -> str:
        return "failed to sign in too often"

    def why(self) -> str:
        return f"locked out for {self.minutes} minutes"


@dataclass(frozen=True, kw_only=True)
class LockoutEnded(Activity):
    """Noticed at the next attempt after the lockout ran out."""

    name: ClassVar[str] = "lockout_ended"

    def says(self) -> str:
        return "may try to sign in again"

    def why(self) -> str:
        return "the lockout ended"


@dataclass(frozen=True, kw_only=True)
class NameBraked(Activity):
    """Too many failed sign-ins as one user name, from any address. The
    user when the name is a user's, else nobody: the name as typed may be
    a password."""

    name: ClassVar[str] = "name_braked"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    user: User | None
    seconds: int

    def says(self) -> str:
        who = user(self.user) if self.user is not None else "an unknown name"
        return f"failed to sign in as {who} too often"

    def why(self) -> str:
        return f"the name waits {self.seconds} seconds"

    def touched(self) -> str | None:
        return self.user.id if self.user else None


@dataclass(frozen=True, kw_only=True)
class CodeBraked(Activity):
    """Too many wrong codes of a user's app in a row, after the right
    password. No code of it is taken for a while."""

    name: ClassVar[str] = "code_braked"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    user: User
    minutes: int

    def says(self) -> str:
        return f"typed too many wrong codes in a row for {user(self.user)}"

    def why(self) -> str:
        wait = f"{self.minutes} minute{'s' if self.minutes != 1 else ''}"
        return f"no code of the app is taken for {wait}"

    def touched(self) -> str | None:
        return self.user.id
