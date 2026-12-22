"""The request a call makes, described without sending it: its method,
its path below ``/v1``, its parameters and body, how long to wait, and
how its answer becomes what the caller gets. ``client`` and ``sync``
send a ``Call``, each in its own way."""

from __future__ import annotations

import functools
from collections.abc import Callable, Coroutine, Mapping
from dataclasses import dataclass, field
from typing import Any, Concatenate, Generic, ParamSpec, TypeVar
from urllib.parse import quote

import httpx

# Seconds to wait: for the service to take the connection, for the answer
# to a call that reads, to one that writes, which the service answers
# once each mail server has, and for an attachment, which may be large.
CONNECT_TIMEOUT = 5.0
TIMEOUT = 30.0
WRITE_TIMEOUT = 120.0
ATTACHMENT_TIMEOUT = 120.0

T = TypeVar("T")
P = ParamSpec("P")


@dataclass(frozen=True, slots=True)
class Call(Generic[T]):
    """One request to the API, and how its answer becomes what the caller
    gets. ``read`` takes the JSON of the answer, None for no content. Its
    repr leaves the body and the headers out: a body may hold the
    credentials of an account or a password."""

    method: str
    path: str
    read: Callable[[Any], T]
    params: dict[str, Any] = field(default_factory=dict)
    json: dict[str, Any] | None = field(default=None, repr=False)
    headers: dict[str, str] = field(default_factory=dict, repr=False)
    # How long to wait, None for as long as its method asks.
    timeout: float | None = None
    # The answer's bytes as they come, not JSON: ``read`` takes them.
    raw: bool = False
    # Changes nothing though its method is not GET.
    only_reads: bool = False

    @property
    def reads(self) -> bool:
        """Whether it changes nothing, so it may be made again."""
        return self.only_reads or self.method.upper() == "GET"

    @property
    def seconds(self) -> float:
        """How long to wait for the answer."""
        if self.timeout is not None:
            return self.timeout
        return TIMEOUT if self.reads else WRITE_TIMEOUT

    @property
    def timeouts(self) -> httpx.Timeout:
        return timeouts(self.seconds)


def timeouts(seconds: float = TIMEOUT) -> httpx.Timeout:
    """How long to wait for the connection, and then for the answer."""
    return httpx.Timeout(seconds, connect=CONNECT_TIMEOUT)


def given(values: Mapping[str, Any] | None) -> dict[str, Any]:
    """Without the entries that are None: those stay out of a request."""
    return {k: v for k, v in (values or {}).items() if v is not None}


def path(*parts: str) -> str:
    """A path below ``/v1``, each part quoted: an id may come from anyone.
    A part that is empty, ``.`` or ``..`` is refused before any request,
    since quoting leaves it as it is and the URL would then name another
    path."""
    for part in parts:
        if part in ("", ".", ".."):
            raise ValueError(f"an id is never empty, . or ..: {part!r}")
    return "/v1/" + "/".join(quote(part, safe="") for part in parts)


def as_is(found: Any) -> Any:
    """The reading of a call whose answer is passed on as it comes."""
    return found


def nothing(found: Any) -> None:
    """The reading of a call whose answer has no content."""
    return None


# --- a client's methods ---------------------------------------------------------------
#
# Each method of a client is one line, made from the function of
# ``endpoints`` that describes its call: it takes that function's
# arguments, sends the call and answers what it reads. Its name, its
# docstring and its signature are the endpoint's.


def awaiting(
    make: Callable[P, Call[T]],
) -> Callable[Concatenate[Any, P], Coroutine[Any, Any, T]]:
    """A method of the async client: the call ``make`` describes, sent."""

    @functools.wraps(make)
    async def method(client: Any, /, *args: P.args, **kwargs: P.kwargs) -> T:
        found: T = await client.send(make(*args, **kwargs))
        return found

    return method


def blocking(make: Callable[P, Call[T]]) -> Callable[Concatenate[Any, P], T]:
    """A method of the sync client: the call ``make`` describes, sent."""

    @functools.wraps(make)
    def method(client: Any, /, *args: P.args, **kwargs: P.kwargs) -> T:
        found: T = client.send(make(*args, **kwargs))
        return found

    return method
