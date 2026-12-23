"""How an answer of the API, or a failure on the way to it, is read: the
JSON of an answer, the error envelope as an ``ApiError``, a service that
cannot be reached or does not answer in time. The same for both
clients."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx

from .calls import Call, T
from .errors import (
    MAY_BE_DONE,
    ApiError,
    MailboxError,
    ServiceTimeoutError,
    ServiceUnavailableError,
)

# The most digits of a wait that is read: 31 years in seconds.
_DIGITS = 9
# What fails before the request went out: nothing was done.
_NEVER_SENT = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.LocalProtocolError,
    httpx.PoolTimeout,
    httpx.ProxyError,
    httpx.UnsupportedProtocol,
)


def answer(response: httpx.Response, *, reads: bool = True) -> Any:
    """The JSON of a read answer, None for no content. Raises ``ApiError``
    for anything but a success, a redirect too, which no client follows,
    and for an answer that is not JSON, or nested too deep to be read.
    ``reads``: whether the call changes nothing."""
    if not response.is_success:
        raise api_error(response, reads=reads)
    if response.status_code == 204:
        return None
    try:
        return response.json()
    except (ValueError, RecursionError):
        raise ApiError(
            response.status_code,
            "unexpected_response",
            "the answer is not JSON",
            may_be_done=not reads,
        ) from None


def read(call: Call[T], response: httpx.Response) -> T:
    """What the caller gets of ``response``. An answer of another shape
    than the API describes, such as one without a field the call reads, is
    an ``ApiError`` too, not an error deep inside the reading. A raw call
    reads the bytes of the answer."""
    raw = call.raw and response.is_success
    found = response.content if raw else answer(response, reads=call.reads)
    try:
        return call.read(found)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ApiError(
            response.status_code,
            "unexpected_response",
            "the answer is not what the API describes",
            may_be_done=not call.reads,
        ) from None


def api_error(response: httpx.Response, *, reads: bool = True) -> ApiError:
    """The error envelope as an ApiError. A validation failure (422) has no
    envelope but a list of what was wrong where, which is what a caller
    needs to correct the call. A limit says in ``Retry-After`` how long to
    wait. A failure without either is not the service's own: a gateway that
    gave up on a call that changes something cannot say whether it was
    done."""
    try:
        body = response.json()
    except (ValueError, RecursionError):
        body = None
    wait = _seconds(response.headers.get("Retry-After", ""))
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        error = body["error"]
        if "code" in error and "message" in error:
            code, message = str(error["code"]), str(error["message"])
            return ApiError(response.status_code, code, message, wait)
    if isinstance(body, dict) and isinstance(body.get("detail"), list):
        reasons = [
            f"{_place(item.get('loc'))}: {item.get('msg', '')}"
            for item in body["detail"]
            if isinstance(item, dict)
        ]
        if reasons:
            reason = "; ".join(reasons)
            return ApiError(response.status_code, "validation_error", reason, wait)
    return ApiError(
        response.status_code,
        "unexpected_response",
        response.reason_phrase,
        wait,
        may_be_done=not reads and response.is_server_error,
    )


def _seconds(wait: str) -> int | None:
    """``Retry-After`` in seconds, None for a date or what is no number."""
    if wait.isascii() and wait.isdigit() and len(wait) <= _DIGITS:
        return int(wait)
    return None


def _place(loc: Any) -> str:
    """Where a validation failed, ``query.limit``, a field of the body by
    its name."""
    if not isinstance(loc, list):
        return ""
    return ".".join(str(part) for part in loc if part != "body")


def unreadable(*, reads: bool = True) -> ApiError:
    """An answer httpx could not read, such as a body that is not what its
    ``Content-Encoding`` says. 502, as a gateway names a bad answer of the
    server behind it."""
    return ApiError(
        502,
        "unexpected_response",
        "the answer could not be read",
        may_be_done=not reads,
    )


def failure(
    exc: httpx.TransportError, base_url: str, seconds: float, *, reads: bool = True
) -> MailboxError:
    """What went wrong on the way: a service that answers too slowly, or
    ends the connection, is running, one that cannot be reached is not.
    Without a connection free the client asked nobody. A call that writes
    may have been done all the same once it went out, so nobody is told
    to change it: a send changed is another send, and one repeated as it
    was goes out once."""
    done = not reads and not isinstance(exc, _NEVER_SENT)
    if isinstance(exc, httpx.PoolTimeout):
        return ServiceTimeoutError(
            "every connection of this client is in use, so the request never "
            "went out. Make fewer calls at once."
        )
    if isinstance(exc, httpx.TimeoutException) and not isinstance(
        exc, httpx.ConnectTimeout
    ):
        what = MAY_BE_DONE if done else "Try a narrower request."
        return ServiceTimeoutError(
            f"mailbox-service did not answer within {seconds:g} s. {what}",
            may_be_done=done,
        )
    if done:
        return ServiceUnavailableError(
            f"mailbox-service at {base_url} ended the connection before it "
            f"answered. {MAY_BE_DONE}",
            may_be_done=True,
        )
    if not isinstance(exc, _NEVER_SENT):
        return ServiceUnavailableError(
            f"mailbox-service at {base_url} ended the connection before it "
            "answered whole. Try again."
        )
    return ServiceUnavailableError(
        f"mailbox-service is not reachable at {base_url}. "
        "Start it with `benethos-mailbox-service serve`."
    )


@contextmanager
def translated(base_url: str, seconds: float, *, reads: bool = True) -> Iterator[None]:
    """A request inside it fails as the clients name it: ``failure`` on
    the way, by whether it only ``reads``, ``unreadable`` for an answer
    httpx could not read. One that fits into no URL, such as a search of
    some ten thousand characters, is a wrong argument, a ``ValueError``
    that does not repeat it."""
    try:
        yield
    except httpx.InvalidURL:
        raise ValueError("the request is too long for a URL") from None
    except httpx.TransportError as exc:
        raise failure(exc, base_url, seconds, reads=reads) from None
    except httpx.HTTPError:
        raise unreadable(reads=reads) from None
