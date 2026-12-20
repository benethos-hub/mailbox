"""Connections: an app a person let reach their mailbox through an
authorization server. The records the seam of the authorization server
speaks in (``data/connect/``), whichever server is behind it.

An app's name and its addresses come from whoever registered it: text of
a stranger, shown and never trusted."""

from __future__ import annotations

from pydantic import AwareDatetime, BaseModel


class ConnectApp(BaseModel):
    """A program registered at the authorization server. ``id``: the id
    the server gave it. ``redirects``: the addresses its sign-in goes
    back to."""

    id: str
    name: str = ""
    redirects: tuple[str, ...] = ()


class ConnectToken(BaseModel):
    """What the authorization server says of a token. A token that does
    not hold is ``active`` false and says nothing more. ``audience``: the
    addresses it was issued for."""

    active: bool
    user_id: str | None = None
    app_id: str | None = None
    audience: tuple[str, ...] = ()
    expires_at: AwareDatetime | None = None


class ConnectSignIn(BaseModel):
    """A sign-in the server hands to this service. ``skip``: the server
    knows the person already, ``user_id`` then names them. ``resource``:
    the addresses the app asked a token for."""

    app: ConnectApp
    skip: bool = False
    user_id: str | None = None
    resource: tuple[str, ...] = ()


class ConnectConsent(BaseModel):
    """A consent the server hands to this service, for a signed-in user.
    ``skip``: the person allowed this app before."""

    app: ConnectApp
    user_id: str
    skip: bool = False
    resource: tuple[str, ...] = ()
    scopes: tuple[str, ...] = ()


class RegisteredApp(BaseModel):
    """An app as the authorization server keeps its registration, with
    or without a connection. ``registered_at``: when it registered,
    where the server says."""

    id: str
    registered_at: AwareDatetime | None = None


class AppConnection(BaseModel):
    """An app a user allowed, until the connection is ended. ``since``:
    when the person allowed it, where the server says."""

    app: ConnectApp
    since: AwareDatetime | None = None
