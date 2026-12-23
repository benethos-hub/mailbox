"""What the client raises. Every error is a ``MailboxError``, and its
message says what went wrong in words a person can act on."""

from __future__ import annotations

# What a caller of a call that writes does where nothing says whether it
# was done.
MAY_BE_DONE = (
    "The request may have been done: repeat a send with the same arguments, "
    "look before repeating anything else."
)


class MailboxError(Exception):
    """Every failure of the client. ``may_be_done``: the request changes
    something, and may have, though no answer of the service says so."""

    def __init__(self, message: str = "", *, may_be_done: bool = False) -> None:
        super().__init__(message)
        self.may_be_done = may_be_done


class ConfigurationError(MailboxError):
    """The client cannot start or send: no token or one no header can
    carry, an address it refuses, or a path for ``request`` that does not
    start with one ``/`` or holds a control character."""


class ServiceUnavailableError(MailboxError):
    """mailbox-service is not running or not reachable, or the connection
    ended before it answered."""


class ServiceTimeoutError(MailboxError):
    """mailbox-service took the request but did not answer in time, or no
    connection of the client came free for it."""


class ApiError(MailboxError):
    """The REST API answered with an error, or a gateway in front of it.
    ``retry_after`` is the seconds its ``Retry-After`` header asks to
    wait, as a limit answers and as the service does while it cannot
    reach its database or its authorization server (503,
    ``service_unavailable``), else None."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        retry_after: int | None = None,
        *,
        may_be_done: bool = False,
    ) -> None:
        said = f"{message} ({code}, HTTP {status})"
        if may_be_done:
            said = f"{said}. {MAY_BE_DONE}"
        super().__init__(said, may_be_done=may_be_done)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after
