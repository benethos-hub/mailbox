"""A send whose answer is lost, or whose answer tells nothing: the mail
may be out. Each adapter then says so, touches nothing, and can be asked
whether the sent folder holds it (``find_sent``)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import anyio
import httpx
import pytest
from pydantic import SecretStr

from benethos_mailbox_service.data.models import FolderRole, MessageUpdate
from benethos_mailbox_service.data.protocols import ApiClient
from benethos_mailbox_service.data.providers.gmail.api import GmailApi
from benethos_mailbox_service.data.providers.microsoft.api import Graph
from benethos_mailbox_service.errors import (
    MailboxServiceError,
    NotSupportedError,
    OutcomeUnknownError,
    ProviderUnavailableError,
)

from ...gmail_fake import FakeGmail
from ...graph_fake import FakeGraph
from ...jmap_fake import USER, FakeJmap
from ...oauth_fake import Tokens
from .gmail_adapter import adapter as gmail
from .jmap_adapter import adapter as jmap
from .microsoft_adapter import adapter as microsoft

RAW = (
    b"From: me@example.org\r\nTo: bob@example.com\r\nSubject: Offer\r\n"
    b"Message-ID: <m1@example.org>\r\nContent-Type: text/plain\r\n\r\nHi\r\n"
)
TO = ["bob@example.com"]

# What the server does once it took the mail: None drops the connection.
Then = Callable[[], httpx.Response]


def _lost() -> httpx.Response:
    raise httpx.ReadTimeout("slow")


def _status(status: int) -> Then:
    return lambda: httpx.Response(status, json={"error": {"message": "x"}})


class LostGraph(FakeGraph):
    then: Then = staticmethod(_lost)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        answer = super().__call__(request)
        sent = request.url.path.endswith("/send") and answer.status_code == 202
        return self.then() if sent else answer


class LostGmail(FakeGmail):
    then: Then = staticmethod(_lost)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        answer = super().__call__(request)
        return self.then() if request.url.path.endswith("/messages/send") else answer


class LostJmap(FakeJmap):
    then: Then = staticmethod(_lost)

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        answer = await super().__call__(request)
        return self.then() if b"EmailSubmission/set" in request.content else answer


UNCLEAR = [_lost, _status(500), _status(502), _status(504)]


@pytest.mark.parametrize("then", UNCLEAR)
async def test_graph_keeps_the_copy_of_a_send_that_may_be_out(then: Then) -> None:
    """The draft it sent has an immutable id: by then it names the copy
    in Sent Items, and deleting it removed the only one."""
    graph = LostGraph()
    graph.then = then
    provider = microsoft(graph)
    with pytest.raises(OutcomeUnknownError):
        await provider.send(RAW, "me@example.org", TO)
    assert len(graph.sent) == 1
    assert await provider.find_sent("<m1@example.org>")
    assert not await provider.find_sent("<other@example.org>")
    after = [r.url.path for r in graph.requests]
    after = after[next(i for i, p in enumerate(after) if p.endswith("/send")) + 1 :]
    assert not [p for p in after if p.endswith("/move")]
    assert not [r for r in graph.requests if r.method == "DELETE"]


async def test_graph_deletes_the_draft_of_a_send_it_refused() -> None:
    class Refusing(FakeGraph):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/send"):
                return httpx.Response(400, json={"error": {"message": "no"}})
            return super().__call__(request)

    graph = Refusing()
    with pytest.raises(MailboxServiceError) as raised:
        await microsoft(graph).send(RAW, "me@example.org", TO)
    assert not isinstance(raised.value, OutcomeUnknownError)
    assert graph.messages == {}


async def test_a_mail_graph_sent_is_sent_whatever_fails_after() -> None:
    class NoFolders(FakeGraph):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if self.sent and "/mailFolders/" in request.url.path:
                return httpx.Response(503, json={})
            return super().__call__(request)

    found = await microsoft(NoFolders()).send(RAW, "me@example.org", TO)
    assert found.sent_copy is None and found.copy_error


@pytest.mark.parametrize("then", UNCLEAR)
async def test_gmail_and_jmap_say_that_a_mail_may_be_out(then: Then) -> None:
    mails, server = LostGmail(), LostJmap()
    mails.then = server.then = then
    with pytest.raises(OutcomeUnknownError):
        await gmail(mails).send(RAW, "me@example.org", TO)
    with pytest.raises(OutcomeUnknownError):
        await jmap(server).send(RAW, USER, TO)
    assert len(server.submissions) == 1


def _without(server: FakeJmap, role: FolderRole) -> FakeJmap:
    for key, mailbox in list(server.mailboxes.items()):
        if mailbox.get("role") == role.value:
            del server.mailboxes[key]
    return server


async def test_jmap_a_mail_stored_and_not_submitted_is_not_found_as_sent() -> None:
    """An account without a drafts folder keeps the mail in the sent
    folder until it is sent. One found there by mistake would end the
    send as gone out."""

    class Unsubmitted(FakeJmap):
        def emailsubmission_set(self, args: Any, using: list[str]) -> list[Any]:
            raise httpx.ReadTimeout("slow")

    server = Unsubmitted()
    provider = jmap(_without(server, FolderRole.DRAFTS))
    with pytest.raises(OutcomeUnknownError):
        await provider.send(RAW, USER, TO)
    assert len(server.emails) == 1 and server.submissions == []
    assert not await provider.find_sent("<m1@example.org>")


async def test_jmap_a_refused_mail_that_stays_is_not_found_as_sent() -> None:
    server = _without(FakeJmap(), FolderRole.DRAFTS)
    server.refuse_submission = {"type": "forbiddenToSend"}
    server.method_errors["Email/set"] = "serverFail"
    provider = jmap(server)
    with pytest.raises(MailboxServiceError):
        await provider.send(RAW, USER, TO)
    assert len(server.emails) == 1
    assert not await provider.find_sent("<m1@example.org>")


async def test_jmap_a_mail_sent_without_a_drafts_folder_is_no_draft() -> None:
    server = _without(FakeJmap(), FolderRole.DRAFTS)
    provider = jmap(server)
    sent = await provider.send(RAW, USER, TO)
    assert sent.sent_copy is not None and sent.sent_copy.keywords == []
    assert await provider.find_sent("<m1@example.org>")


@pytest.mark.parametrize("body", [b"", b"<html>", b"[]", b'{"id": 5}'])
async def test_gmail_an_answer_nobody_can_read_leaves_it_open(body: bytes) -> None:
    """The status says that Gmail took the mail."""
    mails = LostGmail()
    mails.then = lambda: httpx.Response(200, content=body)
    provider = gmail(mails)
    with pytest.raises(OutcomeUnknownError):
        await provider.send(RAW, "me@example.org", TO)


@pytest.mark.parametrize("answer", ["none", "odd", "serverPartialFail"])
async def test_jmap_an_answer_nobody_can_read_leaves_it_open(answer: str) -> None:
    class Odd(FakeJmap):
        def emailsubmission_set(self, args: Any, using: list[str]) -> list[Any]:
            super().emailsubmission_set(args, using)
            if answer == "none":
                return []
            if answer == "odd":
                return [("EmailSubmission/set", {"created": "yes"})]
            return [("error", {"type": answer})]

    server = Odd()
    with pytest.raises(OutcomeUnknownError):
        await jmap(server).send(RAW, USER, TO)
    # What it stored stays: it may be the copy of what went out.
    assert len(server.emails) == 1


async def test_jmap_a_failure_of_the_server_sent_nothing() -> None:
    """RFC 8620 3.6.2: the call made no changes to the server's state."""
    server = FakeJmap()
    server.method_errors["EmailSubmission/set"] = "serverFail"
    with pytest.raises(MailboxServiceError) as raised:
        await jmap(server).send(RAW, USER, TO)
    assert not isinstance(raised.value, OutcomeUnknownError)
    assert server.emails == {}


async def test_a_step_before_the_send_that_is_lost_sent_nothing() -> None:
    """The mail was handed to nobody: a retry with the same key sends."""

    class SlowJmap(FakeJmap):
        def identity_get(self, args: Any, using: list[str]) -> list[Any]:
            raise httpx.ReadTimeout("slow")

    class SlowGraph(FakeGraph):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.method == "POST" and request.url.path.endswith("/messages"):
                raise httpx.ReadTimeout("slow")
            return super().__call__(request)

    class SlowGmail(FakeGmail):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.method == "GET" and request.url.path.endswith("/messages"):
                raise httpx.ReadTimeout("slow")
            return super().__call__(request)

    answer = RAW.replace(b"Subject", b"In-Reply-To: <m0@example.org>\r\nSubject")
    server, graph, mails = SlowJmap(), SlowGraph(), SlowGmail()
    for provider, sender in (
        (jmap(server), USER),
        (microsoft(graph), "me@example.org"),
        (gmail(mails), "me@example.org"),
    ):
        with pytest.raises(ProviderUnavailableError) as raised:
            await provider.send(answer, sender, TO)
        assert not isinstance(raised.value, OutcomeUnknownError)
    assert (server.submissions, graph.sent) == ([], [])


async def test_a_token_that_does_not_come_sent_nothing() -> None:
    """Its refresh got no answer, which is no answer to a send: the mail
    was handed to nobody."""

    class NoToken(Tokens):
        async def access_token(self) -> SecretStr:
            raise OutcomeUnknownError("the sign-in server gave no answer")

    graph, mails = FakeGraph(), FakeGmail()
    for provider in (microsoft(graph, NoToken("t")), gmail(mails, NoToken("t"))):
        with pytest.raises(ProviderUnavailableError) as raised:
            await provider.send(RAW, "me@example.org", TO)
        assert not isinstance(raised.value, OutcomeUnknownError)
    assert (graph.requests, mails.requests) == ([], [])


@pytest.mark.parametrize("status", [429, 503])
async def test_a_busy_server_took_nothing(status: int) -> None:
    graph = LostGraph()
    graph.then = _status(status)
    with pytest.raises(ProviderUnavailableError) as raised:
        await microsoft(graph).send(RAW, "me@example.org", TO)
    assert not isinstance(raised.value, OutcomeUnknownError)


async def test_a_jmap_account_without_a_sent_folder_cannot_look() -> None:
    """No is an answer that sends again."""
    server = _without(FakeJmap(), FolderRole.SENT)
    with pytest.raises(NotSupportedError):
        await jmap(server).find_sent("<m1@example.org>")


async def test_graph_says_that_the_flags_are_changed_and_the_folder_is_not() -> None:
    class NoMove(FakeGraph):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/move"):
                return httpx.Response(500, json={"error": {"message": "x"}})
            return super().__call__(request)

    graph = NoMove()
    message_id = graph.add_message()
    junk = graph.well_known["junkemail"]
    provider = microsoft(graph)
    both = await provider.update_messages(
        [message_id], MessageUpdate(unread=False, folder_ids=[junk])
    )
    failed = both[message_id]
    assert isinstance(failed, MailboxServiceError)
    assert failed.message.endswith("the flags are changed, the folder is not")
    alone = await provider.update_messages(
        [message_id], MessageUpdate(folder_ids=[junk])
    )
    failed = alone[message_id]
    assert isinstance(failed, MailboxServiceError)
    assert "the flags" not in failed.message


@pytest.mark.parametrize("api", [Graph, GmailApi])
async def test_the_rest_a_server_asked_for_outlives_a_request_under_way(
    api: type[Graph] | type[GmailApi],
) -> None:
    """One request answered 429, one sent before it 404 a moment later:
    the next still waits."""
    sent: list[str] = []
    answered = anyio.Event()

    async def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request.url.path.rpartition("/")[2])
        if sent[-1] == "gone":
            await answered.wait()
            return httpx.Response(404, json={})
        if sent[-1] == "busy":
            return httpx.Response(429, headers={"Retry-After": "60"}, json={})
        return httpx.Response(200, json={})

    client = api(Tokens("t"), ApiClient(transport=httpx.MockTransport(answer)))

    async def refused(path: str) -> None:
        with pytest.raises(MailboxServiceError):
            await client.call("GET", path)

    async with anyio.create_task_group() as group:
        group.start_soon(refused, "/gone")
        await anyio.wait_all_tasks_blocked()
        await refused("/busy")
        answered.set()
    await refused("/next")
    assert sent == ["gone", "busy"]
