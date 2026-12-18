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

# Makes a REST client, for one server or for the start.
Connect = Callable[[], MailboxClient]
# Makes a REST client that calls the service with the token given.
ConnectAs = Callable[[str], MailboxClient]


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


__all__ = [
    "Connect",
    "ConnectAs",
    "Environment",
    "MailboxClient",
    "connector",
    "connector_as",
    "from_environment",
    "message_body",
]
