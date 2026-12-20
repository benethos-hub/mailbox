"""Connected apps (CONCEPT 7.9): an app the person allowed or denied,
an app or a user the service refused, a connection ended. The app's name is the one it
gave itself, without control characters. Never a challenge."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar

from ....data.models import ActivityOutcome, User
from ..base import Activity, user


def _app(name: str, app_id: str) -> str:
    return f"{name} ({app_id})"


@dataclass(frozen=True, kw_only=True)
class ConnectionMade(Activity):
    """The person allowed an app. ``hosts``: where its sign-in goes
    back to."""

    name: ClassVar[str] = "made"
    audited: ClassVar[bool] = True

    app_id: str
    app_name: str
    hosts: tuple[str, ...]

    def says(self) -> str:
        hosts = ", ".join(self.hosts)
        return f"connected app {_app(self.app_name, self.app_id)}, back to {hosts}"

    def touched(self) -> str | None:
        return self.app_id


@dataclass(frozen=True, kw_only=True)
class ConnectionDenied(Activity):
    """The person did not allow an app."""

    name: ClassVar[str] = "denied"
    audited: ClassVar[bool] = True

    app_id: str
    app_name: str

    def says(self) -> str:
        return f"did not allow app {_app(self.app_name, self.app_id)}"

    def touched(self) -> str | None:
        return self.app_id


@dataclass(frozen=True, kw_only=True)
class AppRefused(Activity):
    """An app the service refused: it goes back to a host not allowed,
    or asks for an address not served."""

    name: ClassVar[str] = "app_refused"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    app_id: str
    app_name: str
    reason: str

    def says(self) -> str:
        return f"started app {_app(self.app_name, self.app_id)}, refused"

    def why(self) -> str:
        return self.reason

    def touched(self) -> str | None:
        return self.app_id


@dataclass(frozen=True, kw_only=True)
class UserRefused(Activity):
    """A user who may not connect an app now: what keeps it."""

    name: ClassVar[str] = "user_refused"
    audited: ClassVar[bool] = True
    outcome: ClassVar[ActivityOutcome] = "refused"
    level: ClassVar[int] = logging.WARNING

    app_id: str
    app_name: str
    reason: str

    def says(self) -> str:
        return f"may not connect app {_app(self.app_name, self.app_id)}"

    def why(self) -> str:
        return self.reason

    def touched(self) -> str | None:
        return self.app_id


@dataclass(frozen=True, kw_only=True)
class ConnectionEnded(Activity):
    """A connection ended by its user or by whoever manages that user.
    ``sends``: what it left in the outbox, cancelled with it."""

    name: ClassVar[str] = "ended"
    audited: ClassVar[bool] = True

    app_id: str
    app_name: str
    user: User
    sends: int = 0

    def says(self) -> str:
        app = _app(self.app_name, self.app_id)
        return f"ended the connection of app {app} of {user(self.user)}" + _cancelled(
            self.sends
        )

    def touched(self) -> str | None:
        return self.app_id


@dataclass(frozen=True, kw_only=True)
class ConnectionsGone(Activity):
    """The connections of a deleted user ended with it. ``apps``: how
    many, None when the authorization server could not be reached: its
    tokens are refused anyway, since the user is gone."""

    name: ClassVar[str] = "gone_with_user"
    audited: ClassVar[bool] = True

    user: User
    apps: int | None
    sends: int = 0

    def says(self) -> str:
        if self.apps is None:
            apps = "the connections, while the authorization server was away,"
        else:
            apps = f"{self.apps} connection{'' if self.apps == 1 else 's'}"
        return f"ended {apps} of deleted {user(self.user)}" + _cancelled(self.sends)

    def touched(self) -> str | None:
        return self.user.id


@dataclass(frozen=True, kw_only=True)
class AppsRemoved(Activity):
    """Registered apps that no connection named, removed from the
    authorization server once they were a day old. Recorded only when
    one went."""

    name: ClassVar[str] = "apps_removed"

    count: int

    def says(self) -> str:
        apps = f"{self.count} registered app{'' if self.count == 1 else 's'}"
        return f"removed {apps} that no connection named"


def _cancelled(sends: int) -> str:
    if not sends:
        return ""
    return f", cancelled {sends} send{'' if sends == 1 else 's'} in the outbox"
