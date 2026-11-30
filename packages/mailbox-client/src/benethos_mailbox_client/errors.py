"""What the client raises. Every error is a ``MailboxError``, and its
message says what went wrong in words a person can act on."""

from __future__ import annotations


class MailboxError(Exception):
    """Every failure of the client."""


class ConfigurationError(MailboxError):
    """The client cannot start or send: no token, an address it refuses,
    or a path for ``request`` that does not start with one ``/``."""


class ServiceUnavailableError(MailboxError):
    """mailbox-service is not running or not reachable."""


class ServiceTimeoutError(MailboxError):
    """mailbox-service took the request but did not answer in time."""


class ApiError(MailboxError):
    """The REST API answered with an error. ``retry_after`` is the seconds
    its ``Retry-After`` header asks to wait, as a limit answers and as
    the service does while it cannot reach its database (503,
    ``service_unavailable``), else None."""

    def __init__(
        self, status: int, code: str, message: str, retry_after: int | None = None
    ) -> None:
        super().__init__(f"{message} ({code}, HTTP {status})")
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after
