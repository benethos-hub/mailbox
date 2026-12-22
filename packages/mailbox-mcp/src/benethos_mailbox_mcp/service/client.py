"""The REST client of the tools: the package benethos-mailbox-client,
its client for async code and the body of a message as the API takes
it. ``models`` names its records, ``errors`` its errors."""

from __future__ import annotations

from collections.abc import Callable

from benethos_mailbox_client import (
    Environment,
    MailboxClient,
    from_environment,
    message_body,
)

from ..settings import Base

# Makes a REST client, for one server or for the start.
Connect = Callable[[], MailboxClient]
# Makes a REST client that calls the service with the token given.
ConnectAs = Callable[[str], MailboxClient]
# Stands in for a caller's token in the check at start. Never sent.
_STAND_IN = "checked-at-start"


def environment_of(settings: Base, token: str = "") -> Environment:
    """The service as the settings of a program name it, with ``token``
    where the program has one of its own. Without an address, the
    client's default."""
    return Environment(
        url=(settings.service_url or from_environment().url).rstrip("/"),
        token=token,
        allow_http=settings.service_allow_http,
    )


def connector(environment: Environment) -> Connect:
    """Clients for the service ``environment`` names, as it was read."""

    def connect() -> MailboxClient:
        return MailboxClient(
            environment.url, environment.token, allow_http=environment.allow_http
        )

    return connect


def connector_as(environment: Environment) -> ConnectAs:
    """Clients for the service ``environment`` names, each with the token
    of a caller in place of the environment's."""

    def connect(token: str) -> MailboxClient:
        return MailboxClient(environment.url, token, allow_http=environment.allow_http)

    return connect


async def check(environment: Environment) -> None:
    """Raises the client's ``ConfigurationError`` for an address of the
    service it refuses, as each caller's client would: one is made with
    a stand-in for a token and closed at once. Nothing is sent."""
    made = connector_as(environment)(_STAND_IN)
    await made.aclose()


__all__ = [
    "Connect",
    "ConnectAs",
    "Environment",
    "MailboxClient",
    "check",
    "connector",
    "connector_as",
    "environment_of",
    "message_body",
]
