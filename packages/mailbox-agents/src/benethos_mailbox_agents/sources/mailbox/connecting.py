"""A :class:`Mailbox` over a client of its own, with a transport that reads
no proxy and no certificate setting from the environment."""

from __future__ import annotations

import ssl
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx

from benethos_mailbox_client import ConfigurationError, MailboxClient

from ...errors import ConfigError
from .service import Mailbox

__all__ = ["connect"]


@asynccontextmanager
async def connect(
    base_url: str,
    token: str,
    *,
    allow_http: bool = False,
    verify: ssl.SSLContext | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AsyncIterator[Mailbox]:
    """A :class:`Mailbox` over a client of its own, closed on the way out.

    Without a transport of a test, the client gets one that reads no proxy
    and no certificate setting from the environment, as the gateway does.
    ``verify`` replaces the roots of certifi, as an own CA needs.
    """
    if transport is None:
        transport = httpx.AsyncHTTPTransport(
            trust_env=False, verify=True if verify is None else verify
        )
    try:
        client = MailboxClient(
            base_url=base_url, token=token, transport=transport, allow_http=allow_http
        )
    except ConfigurationError as exc:
        # The client names its own settings, the agents read theirs.
        named = str(exc).replace("MAILBOX_SERVICE_", "MAILBOX_AGENTS_SERVICE_")
        raise ConfigError(f"the mailbox service: {named}") from None
    async with Mailbox(client) as mailbox:
        yield mailbox
