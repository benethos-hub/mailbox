"""JSON over HTTPS to the known hosts of a provider: an OAuth token
endpoint, a mail API such as Microsoft Graph.

The hosts come from this code or the operator's settings, never from what
a user typed, so the forgery guards of ``safe`` are not needed here. Still:
HTTPS only, certificates verified, no proxy from the environment, a
timeout and a size limit. Failures to reach the host become
``ProviderUnavailableError``. Any answer, whatever its status, goes back to
the caller, which knows what the provider means by it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from ....common import mail_sizes
from ....common.numbers import whole
from ....errors import (
    BadRequestError,
    ConflictError,
    MailboxServiceError,
    NotFoundError,
    OutcomeUnknownError,
    ProviderAuthError,
    ProviderError,
    ProviderUnavailableError,
)
from .base import (
    FAILED,
    new_client,
    parse_url,
    read_capped,
    still_open,
    unreachable,
)

TIMEOUT = 30.0
# An answer that carries a whole message.
MAX_BYTES = mail_sizes.MESSAGE_BYTES
# A server that asks to be asked again later, or a gateway before it.
BUSY = frozenset({429, 502, 503, 504})
# Of a send: the server failed at it, or a gateway waited for it in vain.
# The mail may be out. 429 and 503 refuse before the work.
UNCLEAR = frozenset({500, 502, 504})

# Segments of a path that name another place once the path is resolved,
# which an id set into it with ``path_part`` may be: refused before
# anything is sent.
NO_SEGMENTS = frozenset({"", ".", ".."})

# A query: names and values, or pairs where a name repeats.
Params = Mapping[str, str] | Sequence[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class Answer:
    status: int
    body: bytes
    headers: Mapping[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def retry_after(self) -> float:
        """The seconds the server asks to wait, 0 when it asks nothing."""
        # Nine digits are thirty years: more is no time to wait.
        return float(whole(self.headers.get("retry-after"), digits=9) or 0)

    def json(self) -> Any:
        """The body as JSON, or ``ProviderError`` when it is none."""
        try:
            return json.loads(self.body) if self.body else None
        except ValueError:
            raise ProviderError("the provider answered with no valid JSON") from None


# What makes this project's error of a refusal's text.
Make = Callable[[str], MailboxServiceError]


def standard_refusals(credential: str) -> dict[int, Make]:
    """What a refusal means alike on every provider's API: 401 the
    credential, said in ``credential``, 400 and 409 the request, 404
    nothing there. A 403 is none of these: the server took the credential
    and refused the request, a ``ProviderError`` as any other refusal."""
    return {
        401: lambda _: ProviderAuthError(credential),
        400: BadRequestError,
        404: NotFoundError,
        409: ConflictError,
    }


def path_part(value: object) -> str:
    """A value as one part of a path, every reserved character quoted."""
    return quote(str(value), safe="")


def refuse_dot_segments(url: str) -> None:
    """Refuse ``url`` when a segment of its path is empty, ``.`` or ``..``:
    as one that is not there, without naming the value."""
    if any(part in NO_SEGMENTS for part in urlsplit(url).path.split("/")[1:]):
        raise NotFoundError("the provider has nothing at such a path")


def refused(
    answer: Answer,
    who: str,
    text: str,
    errors: Mapping[int, Make],
    code: object = None,
) -> MailboxServiceError:
    """A request the server refused, as this project's error: what
    ``errors`` makes of its status with ``text``, else for a busy server
    when to ask again, else a ``ProviderError``. ``who`` names the server,
    ``code`` what it called the error, the status without one."""
    make = errors.get(answer.status)
    if make is not None:
        return make(text)
    if answer.status in BUSY:
        wait = answer.retry_after
        later = f", retry after {wait:.0f}s" if wait else ""
        return ProviderUnavailableError(
            f"{who} is busy{later} ({code or answer.status})"
        )
    return ProviderError(text)


def of_a_send(answer: Answer, failure: MailboxServiceError) -> MailboxServiceError:
    """``failure`` as what became of a send: one that does not tell
    whether the mail went out is an ``OutcomeUnknownError``, so it is
    looked for and not simply sent again."""
    if answer.status in UNCLEAR:
        return OutcomeUnknownError(failure.message)
    return failure


class ApiClient:
    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = TIMEOUT,
        max_bytes: int = MAX_BYTES,
    ) -> None:
        self._client = new_client(transport, timeout)
        self._max_bytes = max_bytes

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Params | None = None,
        form: Mapping[str, str] | None = None,
        json_body: Any = None,
        content: bytes | None = None,
    ) -> Answer:
        target = parse_url(url)
        if target.scheme != "https":
            raise ProviderError(f"refused to call {target.host}: HTTPS only")
        refuse_dot_segments(url)
        request = self._client.build_request(
            method,
            target,
            headers=dict(headers or {}),
            params=_pairs(params) if params else None,
            data=dict(form) if form is not None else None,
            json=json_body,
            content=content,
        )
        still_open(self._client)
        try:
            response = await self._client.send(request, stream=True)
            try:
                body = await read_capped(response, target.host, self._max_bytes)
            finally:
                await response.aclose()
        except FAILED as exc:
            raise unreachable(exc, target.host) from None
        return Answer(response.status_code, body, dict(response.headers))

    async def close(self) -> None:
        await self._client.aclose()


def _pairs(params: Params) -> tuple[tuple[str, str], ...]:
    return tuple(params.items()) if isinstance(params, Mapping) else tuple(params)
