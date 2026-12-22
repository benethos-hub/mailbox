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
from .errors import ApiError, MailboxError, ServiceTimeoutError, ServiceUnavailableError

# The most digits of a wait that is read: 31 years in seconds.
_DIGITS = 9


def answer(response: httpx.Response) -> Any:
    """The JSON of a read answer, None for no content. Raises ``ApiError``
    for anything but a success, a redirect too, which no client follows,
    and for an answer that is not JSON."""
    if not response.is_success:
        raise api_error(response)
    if response.status_code == 204:
        return None
    try:
        return response.json()
    except ValueError:
        raise ApiError(
            response.status_code, "unexpected_response", "the answer is not JSON"
        ) from None


def read(call: Call[T], response: httpx.Response) -> T:
    """What the caller gets of ``response``. An answer of another shape
    than the API describes, such as one without a field the call reads, is
    an ``ApiError`` too, not an error deep inside the reading. A raw call
    reads the bytes of the answer."""
    raw = call.raw and response.is_success
    found = response.content if raw else answer(response)
    try:
        return call.read(found)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ApiError(
            response.status_code,
            "unexpected_response",
            "the answer is not what the API describes",
        ) from None


def api_error(response: httpx.Response) -> ApiError:
    """The error envelope as an ApiError. A validation failure (422) has no
    envelope but a list of what was wrong where, which is what a caller
    needs to correct the call. A limit says in ``Retry-After`` how long to
    wait."""
    try:
        body = response.json()
    except ValueError:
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
        response.status_code, "unexpected_response", response.reason_phrase, wait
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


def unreadable() -> ApiError:
    """An answer httpx could not read, such as a body that is not what its
    ``Content-Encoding`` says. 502, as a gateway names a bad answer of the
    server behind it."""
    return ApiError(502, "unexpected_response", "the answer could not be read")


def failure(
    exc: httpx.TransportError, base_url: str, seconds: float, *, reads: bool = True
) -> MailboxError:
    """What went wrong on the way: a service that answers too slowly is
    running, one that cannot be reached is not. A call that writes may
    have been done all the same, so nobody is told to change it: a send
    changed is another send, and one repeated as it was goes out once."""
    if isinstance(exc, httpx.TimeoutException) and not isinstance(
        exc, httpx.ConnectTimeout
    ):
        what = "Try a narrower request." if reads else MAY_BE_DONE
        return ServiceTimeoutError(
            f"mailbox-service did not answer within {seconds:g} s. {what}",
            may_be_done=not reads,
        )
    return ServiceUnavailableError(
        f"mailbox-service is not reachable at {base_url}. "
        "Start it with `benethos-mailbox-service serve`."
    )


# What a caller of a call that writes does after no answer came in time.
MAY_BE_DONE = (
    "The request may have been done: repeat a send with the same arguments, "
    "look before repeating anything else."
)


@contextmanager
def translated(base_url: str, seconds: float, *, reads: bool = True) -> Iterator[None]:
    """A request inside it fails as the clients name it: ``failure`` on
    the way, by whether it only ``reads``, ``unreadable`` for an answer
    httpx could not read."""
    try:
        yield
    except httpx.TransportError as exc:
        raise failure(exc, base_url, seconds, reads=reads) from None
    except httpx.HTTPError:
        raise unreadable() from None
