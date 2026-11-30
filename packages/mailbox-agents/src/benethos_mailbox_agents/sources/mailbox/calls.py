"""Await a call of the mailbox client and turn what it raises into an
error of :mod:`errors`."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import TypeVar

from benethos_mailbox_client import (
    ApiError,
    ConfigurationError,
    MailboxError,
    ServiceTimeoutError,
    ServiceUnavailableError,
)

from ...errors import (
    ChangesExpiredError,
    ConfigError,
    MailboxRefusedError,
    MailboxUnavailableError,
    MessageGoneError,
)

__all__ = ["call"]

T = TypeVar("T")


async def call(pending: Awaitable[T]) -> T:
    """Await a call of the client and translate what it raises."""
    try:
        return await pending
    except ApiError as exc:
        if exc.status == 410 and exc.code == "changes_expired":
            raise ChangesExpiredError("the feed state has expired") from None
        # What an account cannot do, a keyword on POP3 or a draft
        # without a drafts folder: a refusal of this request, the service
        # is there.
        unsupported = exc.status == 501 and exc.code == "not_supported"
        if (exc.status >= 500 or exc.status == 429) and not unsupported:
            raise MailboxUnavailableError(
                f"the mailbox service answered {exc.status} ({exc.code})"
            ) from None
        refused = MessageGoneError if exc.status == 404 else MailboxRefusedError
        raise refused(
            f"the mailbox service refused: {exc.code}",
            status=exc.status,
            reason=exc.code,
        ) from None
    except (ServiceUnavailableError, ServiceTimeoutError) as exc:
        raise MailboxUnavailableError(
            f"the mailbox service is away ({type(exc).__name__})"
        ) from None
    except ConfigurationError as exc:
        raise ConfigError(f"the mailbox service: {exc}") from None
    except MailboxError as exc:
        raise MailboxUnavailableError(
            f"the mailbox service failed ({type(exc).__name__})"
        ) from None
    except RecursionError:
        # The client reads JSON nested too deep for the parser, and catches
        # only a ValueError of it.
        raise MailboxUnavailableError(
            "the mailbox service answered JSON nested too deep"
        ) from None
