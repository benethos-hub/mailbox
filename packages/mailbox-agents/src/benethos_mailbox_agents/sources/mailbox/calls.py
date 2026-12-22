"""Await a call of the mailbox client and turn what it raises into an
error of :mod:`errors`. A limit of the service on requests is waited out
here, since ending the pass for it would start the pass anew."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TypeVar

from benethos_mailbox_client import (
    ApiError,
    ConfigurationError,
    MailboxError,
    ServiceTimeoutError,
    ServiceUnavailableError,
)

from ...errors import (
    AccountUnavailableError,
    ChangesExpiredError,
    ConfigError,
    MailboxRefusedError,
    MailboxUnavailableError,
    MessageGoneError,
)

__all__ = ["Pause", "call", "no_wait"]

T = TypeVar("T")

# How often a call past the service's limit is made again, and the longest
# wait the service may ask for: a longer one is no pace but a lockout.
LIMITED_TRIES = 5
LONGEST_WAIT = 60

# Waits so many seconds.
Pause = Callable[[float], Awaitable[None]]


async def no_wait(seconds: float) -> None:
    """The wait of whoever may not wait, such as a page a person looks at:
    a limit is a service that does not answer now."""
    raise MailboxUnavailableError("the mailbox service answered 429 (rate_limited)")


async def call(
    ask: Callable[[], Awaitable[T]], pause: Pause, *, account_id: str | None = None
) -> T:
    """Make the call ``ask`` and translate what it raises. One past the
    limit of the token is made again after the wait the service names, a
    few times. ``account_id``: the account it is about, so an account that
    does not answer is told from a service that does not."""
    for _ in range(LIMITED_TRIES):
        try:
            return await _translated(ask, account_id)
        except _LimitedError as exc:
            wait = exc.wait
        await pause(wait)
    try:
        return await _translated(ask, account_id)
    except _LimitedError:
        raise MailboxUnavailableError(
            "the mailbox service answered 429 (rate_limited)"
        ) from None


class _LimitedError(Exception):
    """Past the limit of the token, for ``wait`` seconds."""

    def __init__(self, wait: int) -> None:
        super().__init__(wait)
        self.wait = wait


async def _translated(ask: Callable[[], Awaitable[T]], account_id: str | None) -> T:
    try:
        return await ask()
    except ApiError as exc:
        raise _of(exc, account_id) from None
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


def _of_the_account(exc: ApiError) -> bool:
    """Whether an answer says that one account cannot be reached for now:
    its provider does not answer or refuses, or its stored sign-in is
    missing or cannot be read, as after a restore with another key."""
    if exc.code in ("credential_missing", "credential_unreadable"):
        return True
    away = exc.status >= 500 or exc.status == 429
    return away and exc.code.startswith("provider_")


def _of(exc: ApiError, account_id: str | None) -> Exception:
    """The error of the agents for an answer of the service."""
    if exc.status == 410 and exc.code == "changes_expired":
        return ChangesExpiredError("the feed state has expired")
    wait = exc.retry_after
    # A limit on sends has a code of its own and is not waited for.
    if exc.status == 429 and exc.code == "rate_limited" and wait is not None:
        if wait <= LONGEST_WAIT:
            return _LimitedError(wait)
    said = f"the mailbox service answered {exc.status} ({exc.code})"
    if account_id is not None and _of_the_account(exc):
        return AccountUnavailableError(said, account_id)
    # What an account cannot do, a keyword on POP3 or a draft without a
    # drafts folder: a refusal of this request, the service is there.
    unsupported = exc.status == 501 and exc.code == "not_supported"
    if (exc.status >= 500 or exc.status == 429) and not unsupported:
        return MailboxUnavailableError(said)
    refused = MessageGoneError if exc.status == 404 else MailboxRefusedError
    return refused(
        f"the mailbox service refused: {exc.code}", status=exc.status, reason=exc.code
    )
