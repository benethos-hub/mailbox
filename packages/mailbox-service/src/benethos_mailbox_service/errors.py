"""Error hierarchy, shared by every layer.

Cross-cutting like ``config``: imports no layer. An error names what went
wrong with a stable ``code`` and carries no HTTP status. ``web.api.errors`` maps
each class onto one, so the domain and the data layer stay free of HTTP.
"""

from __future__ import annotations

from dataclasses import dataclass

from benethos_mailbox_common.storage import errors as storage_errors


class MailboxServiceError(Exception):
    """Base class of every anticipated failure."""

    code = "internal_error"

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        # What was given and refused, by its name in the API. A page marks
        # that field. The API answers without it.
        self.field = field

    def noting(self, note: str) -> MailboxServiceError:
        """The same failure, with what is so now added to its message, as
        a step that failed after another one was done."""
        self.message = f"{self.message}: {note}"
        self.args = (self.message,)
        return self


class NotFoundError(MailboxServiceError, storage_errors.NotFoundError):
    code = "not_found"


class MessageNotFoundError(NotFoundError):
    """The message itself is not where it was said to be. The sync of ids
    acts on this alone, not on a missing attachment, draft or folder."""


def missing(what: str, name: str | None = None) -> NotFoundError:
    """``<what> <name> not found``: a record or an item that is not there."""
    return NotFoundError(f"{what} {name} not found" if name else f"{what} not found")


def missing_message(name: str | None = None) -> MessageNotFoundError:
    """``message <name> not found``, as ``missing`` for a message."""
    return MessageNotFoundError(
        f"message {name} not found" if name else "message not found"
    )


class BadRequestError(MailboxServiceError):
    """The request is well-formed but makes no sense, e.g. an unknown right."""

    code = "bad_request"


class UnauthorizedError(MailboxServiceError):
    """No valid credential: missing, wrong, expired, revoked, or user disabled."""

    code = "unauthorized"


class SignInOverError(UnauthorizedError):
    """A sign-in that waits for its second step no longer holds."""


class ForbiddenError(MailboxServiceError):
    """The caller may see the account, but not do this."""

    code = "forbidden"


class RecipientNotAllowedError(ForbiddenError):
    """No grant of the caller allows sending to these recipients."""

    code = "recipient_not_allowed"


class SetupRequiredError(MailboxServiceError):
    """The service has no way to authenticate anyone yet."""

    code = "setup_required"


class MasterKeyMissingError(SetupRequiredError):
    """The database holds keys and the service no master key to open them.
    ``where`` is the place it looked at, a path of the host among them:
    for the operator at the command line, never part of the message, which
    a caller of the API reads."""

    def __init__(self, where: str) -> None:
        super().__init__("the service holds no master key")
        self.where = where


class CredentialError(MailboxServiceError):
    """A stored credential cannot be decrypted."""

    code = "credential_unreadable"


class CredentialMissingError(CredentialError):
    """The account has no credential of the kind its sign-in needs."""

    code = "credential_missing"


class ConflictError(MailboxServiceError, storage_errors.ConflictError):
    """The record collides with what is stored: an id or a unique value
    taken, or a reference to a record that is gone."""

    code = "conflict"


class ChangesExpiredError(MailboxServiceError):
    """A point in the change feed older than the changes kept, or one this
    service never handed out. The client starts again from a new state."""

    code = "changes_expired"


class IdempotencyConflictError(ConflictError):
    """An Idempotency-Key used again with a different request."""

    code = "idempotency_conflict"


class RateLimitedError(MailboxServiceError):
    """The caller asked too often. ``retry_after`` is in seconds."""

    code = "rate_limited"

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class CodeWaitError(RateLimitedError):
    """Too many wrong codes of an app: none is taken for a while.
    Another second step passes."""

    def __init__(self, retry_after: int) -> None:
        minutes = max(1, -(-retry_after // 60))
        super().__init__(
            "too many wrong codes of the app, one is taken again in "
            f"{minutes} minute{'s' if minutes != 1 else ''}. "
            "A passkey or a recovery code works now",
            retry_after=retry_after,
        )


class SendLimitError(RateLimitedError):
    """The caller has sent as many mails in 24 hours as its grants allow."""

    code = "send_limit_reached"


class StorageError(MailboxServiceError, storage_errors.StorageError):
    """The service's own storage failed: busy, damaged or unreadable."""

    code = "storage_error"


class StorageInUseError(StorageError, storage_errors.StorageInUseError):
    """A running service holds the lock of the database on a server."""


class SchemaNotEmptyError(StorageError, storage_errors.SchemaNotEmptyError):
    """A schema on a server that holds tables, where a restore or a move
    goes into an empty one only."""


class StorageUnavailableError(StorageError, storage_errors.StorageUnavailableError):
    """The service's own database cannot be reached, for now. Its message
    is the same whatever happened: ``cause`` says what, for the log
    alone, and ``retry_after`` the seconds until the next attempt."""

    code = "service_unavailable"
    MESSAGE = "the service is not available at the moment"

    def __init__(self, retry_after: int, cause: str = "") -> None:
        super().__init__(self.MESSAGE)
        self.retry_after = retry_after
        self.cause = cause


class NotSupportedError(MailboxServiceError):
    """The provider behind an account cannot do what was asked."""

    code = "not_supported"


class ProviderAuthError(MailboxServiceError):
    """The provider rejected the stored credentials. The account needs a reconnect."""

    code = "provider_auth_failed"


@dataclass(frozen=True, slots=True)
class Refusal:
    """A command a mail server refused. ``code``: the response code it
    named (RFC 5530), in capitals, None where it named none."""

    code: str | None


class ProviderError(MailboxServiceError):
    """The provider failed or was unreachable. ``refusal`` where a mail
    server refused the command, so no adapter reads it from the words."""

    code = "provider_error"

    def __init__(
        self, message: str, field: str | None = None, refusal: Refusal | None = None
    ) -> None:
        super().__init__(message, field)
        self.refusal = refusal


class AppRefusedError(ProviderError):
    """The provider refused the service's own app: its client id, its
    secret or how it is registered. No account is to blame."""


class ProviderUnavailableError(ProviderError):
    """The provider did not answer or dropped the connection. Worth retrying."""

    code = "provider_unavailable"


class OutcomeUnknownError(ProviderUnavailableError):
    """The request went out and the answer did not come: whether the
    provider did what it asked cannot be told. A caller sees the same as
    for a provider away. The outbox does not simply send again."""


class AccountChangedError(ProviderUnavailableError):
    """The settings or the credential of the account changed, or it was
    removed, while this was under way. Asked again, it goes by what the
    account is now. Says nothing about the server."""

    MESSAGE = "the account was changed meanwhile: ask again"

    def __init__(self) -> None:
        super().__init__(self.MESSAGE)


class ConnectError(MailboxServiceError):
    """The authorization server of connections answered what this service
    does not understand. Its message never holds the server's text."""

    code = "connect_error"


class ConnectUnavailableError(ConnectError):
    """The authorization server of connections cannot be reached, for
    now. ``retry_after``: the seconds until the next attempt."""

    code = "service_unavailable"
    MESSAGE = "the sign-in of connected apps is not available at the moment"

    def __init__(self, retry_after: int = 30) -> None:
        super().__init__(self.MESSAGE)
        self.retry_after = retry_after


# What the storage of mailbox-common raises for the service: its own
# classes, each a subclass of the one of the storage.
STORAGE_ERRORS = storage_errors.Errors(
    failed=StorageError,
    conflict=ConflictError,
    missing=missing,
    in_use=StorageInUseError,
    not_empty=SchemaNotEmptyError,
    unavailable=StorageUnavailableError,
)
