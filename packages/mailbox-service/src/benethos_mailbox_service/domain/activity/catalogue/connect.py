"""Connected apps (CONCEPT 7.9): an app the person allowed or denied,
and an app or a user the service refused. The app's name is the one it
gave itself, without control characters. Never a challenge."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import ClassVar

from ....data.models import ActivityOutcome
from ..base import Activity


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
