"""The Gmail API on the wire, for one account: each request with its
access token, a refused token renewed once, an error of Gmail's own side
tried again where that is safe, a pause Gmail asks for kept,
the labels kept a minute, and Gmail's errors as this project's."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, TypeVar

import anyio
from pydantic import BaseModel

from ....common import mail_sizes
from ....common.ratelimit import backoff
from ....errors import (
    MailboxServiceError,
    ProviderUnavailableError,
)
from ...protocols import (
    Answer,
    ApiClient,
    Params,
    of_a_send,
    path_part,
    refused,
    standard_refusals,
    wire,
)
from ..base import TokenSource
from ..tokenapi import TokenApi, signed
from .shapes import Failure, Label, Labels, Page

# DEBUG alone: the data layer decides nothing (docs/mailbox-service/LOGGING.md rule
# 6.2).
log = logging.getLogger(__name__)

GMAIL = "https://gmail.googleapis.com"
MAILBOX = "/gmail/v1/users/me"
# How long the labels are taken as they were: a label made elsewhere
# shows up after this at the latest.
LABELS_FOR = 60.0
# Why Gmail answers 403 when it wants to be asked less often.
_SLOW_DOWN = frozenset({"rateLimitExceeded", "userRateLimitExceeded"})
# Errors of Gmail's own side, such as 500 backendError, which Gmail asks
# to try again with exponential backoff: how often, and the first pause.
_AGAIN = frozenset({500, 502, 503, 504})
ATTEMPTS = 3
FIRST_PAUSE = 1.0
# Requests that change nothing when they run twice, besides GET, PUT and
# DELETE: setting labels, and into and out of the trash.
_SETS = ("/modify", "/batchModify", "/batchDelete", "/trash", "/untrash")

S = TypeVar("S", bound=BaseModel)
P = TypeVar("P", bound=Page)


class GmailApi(TokenApi):
    who = "gmail"

    def __init__(
        self,
        tokens: TokenSource,
        http: ApiClient | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = anyio.sleep,
    ) -> None:
        # Gmail answers a source in base64 inside JSON: its own client
        # takes an answer that size.
        own = http or ApiClient(max_bytes=mail_sizes.ENCODED_MESSAGE_BYTES)
        super().__init__(tokens, own, clock, sleep)
        self._labels: list[Label] | None = None
        self._labels_at = 0.0

    async def call(
        self,
        method: str,
        path: str,
        *,
        params: Params | None = None,
        json_body: Any = None,
        sends: bool = False,
    ) -> Answer:
        """One request. ``path`` below the mailbox, e.g. ``/messages``.
        While Gmail asked to be left alone, nothing is sent. A request that
        changes nothing twice is tried again after an error of Gmail's own
        side, with a growing pause, as Gmail asks. ``sends``: the request
        sends a mail (``of_a_send``)."""
        self._rested("gmail")
        tries = ATTEMPTS if _repeatable(method, path) else 1
        for attempt in range(tries):
            if attempt:
                await self._sleep(backoff(attempt - 1, base=FIRST_PAUSE))
            answer = await self._signed(method, path, params, json_body)
            if answer.ok:
                return answer
            if answer.status not in _AGAIN or answer.retry_after > 0:
                break
            log.debug("gmail answered %d on attempt %d", answer.status, attempt + 1)
        failure = _failure(answer)
        rest = answer.retry_after
        if isinstance(failure, ProviderUnavailableError) and rest > 0:
            self._rest(rest)
            log.debug("gmail asked to wait %.0fs", rest)
        raise of_a_send(answer, failure) if sends else failure

    async def _signed(
        self, method: str, path: str, params: Params | None, json_body: Any
    ) -> Answer:
        """One request with the access token, renewed once where Gmail
        refuses it."""

        def send(token: str) -> Awaitable[Answer]:
            return self._http.request(
                method,
                f"{GMAIL}{MAILBOX}{path}",
                headers={"Authorization": f"Bearer {token}"},
                params=params,
                json_body=json_body,
            )

        return await signed(self.tokens, send)

    async def pages(
        self, shape: type[P], path: str, params: list[tuple[str, str]]
    ) -> AsyncIterator[P]:
        """Every page of a list read as ``shape``, each asked with
        ``params`` and the token of the page before."""
        token: str | None = None
        while True:
            asked = [*params, ("pageToken", token)] if token else params
            page = await self.read(shape, "GET", path, params=asked)
            yield page
            token = page.next_page_token
            if not token:
                return

    async def labels(self) -> list[Label]:
        """Every label of the mailbox, without counts."""
        if self._labels is None or self._clock() - self._labels_at > LABELS_FOR:
            found = await self.read(Labels, "GET", "/labels")
            self._labels = found.labels
            self._labels_at = self._clock()
        return self._labels

    async def label(self, label_id: str) -> Label:
        """One label, with its counts."""
        return await self.read(Label, "GET", f"/labels/{path_part(label_id)}")

    async def make_label(self, name: str) -> Label:
        """A label shown in the list of labels and on the mail, as a
        person sees a folder or a category in Outlook. The labels are read
        again after it."""
        try:
            return await self.read(
                Label,
                "POST",
                "/labels",
                json_body={
                    "name": name,
                    "labelListVisibility": "labelShow",
                    "messageListVisibility": "show",
                },
            )
        finally:
            self.forget()

    def forget(self) -> None:
        """The labels read again: they changed, or a new sign-in may see
        others."""
        self._labels = None


def _repeatable(method: str, path: str) -> bool:
    """Whether a request changes nothing more when it runs twice. A send
    or a new draft would be there twice."""
    return method in ("GET", "PUT", "DELETE") or path.endswith(_SETS)


def _failure(answer: Answer) -> MailboxServiceError:
    """Gmail's error as this project's, with Gmail's message and reason."""
    found = wire.read(Failure, answer.body)
    error = found.error if found and found.error else None
    reasons = {r.reason for r in error.errors if r.reason} if error else set()
    message = (error.message if error else None) or "request failed"
    code = next(iter(sorted(reasons)), None) or (error.status if error else None)
    text = f"gmail: {message} ({code or answer.status})"
    if answer.status == 403 and reasons & _SLOW_DOWN:
        return ProviderUnavailableError(f"gmail is busy ({code})")
    errors = standard_refusals("gmail refused the access token: sign in again")
    return refused(answer, "gmail", text, errors, code)
