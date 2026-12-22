"""Users of the service, never a secret of theirs but a password made
for one, shown once."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .rights import Grant
from .secrets import Secret


@dataclass(frozen=True, slots=True)
class User:
    """Someone or something that calls the service. ``service`` are its
    rights bound to no account, ``ui_sign_in`` whether it may sign in to
    the UI, ``second_factor`` whether the second factor follows its
    password. ``attach_urls`` are its own addresses the MCP server may
    fetch a file to attach from, empty from a service that sends none.
    The API reads them alone: they change on the pages of the UI.
    ``description`` is one line of what it is or is for, None while none
    is set and from a service that sends none."""

    id: str
    name: str
    roles: tuple[str, ...]
    service: tuple[str, ...]
    grants: tuple[Grant, ...]
    disabled: bool
    ui_sign_in: bool
    has_password: bool
    must_change: bool
    last_sign_in_at: datetime | None
    second_factor: bool
    attach_urls: tuple[str, ...] = ()
    description: str | None = None


@dataclass(frozen=True, slots=True)
class NewPassword:
    """A password set for a user, who must change it at its next sign-in.
    ``password`` is the one the service made, shown this once, None when
    the caller gave one."""

    password: Secret | None
    must_change: bool
