"""The outbox when the outcome of a send cannot be told: a connection
that drops once the server took the message, a service that stopped
while sending. Found in the sent folder, it went out. Where the account
cannot look, it is never sent again. Else it is looked for once more
after a while, and only then sent anew. Never twice."""

from __future__ import annotations

import asyncio
import smtplib
from datetime import timedelta

import httpx
import pytest

from benethos_mailbox_service.data.models import (
    Message,
    OutboxJob,
    ProviderType,
    SentMessage,
)
from benethos_mailbox_service.data.protocols.http.base import unreachable
from benethos_mailbox_service.data.protocols.smtp import (
    Server,
    SmtpLogin,
    SmtpSession,
)
from benethos_mailbox_service.domain.mailbox.calls import Calls
from benethos_mailbox_service.domain.mailbox.outgoing import sending
from benethos_mailbox_service.domain.mailbox.outgoing.outbox import queued
from benethos_mailbox_service.errors import (
    ConflictError,
    NotSupportedError,
    OutcomeUnknownError,
    ProviderUnavailableError,
)

from ....conftest import ADMIN, create_account
from ....smtp_fake import FakeSmtpServer
from .outbox_helpers import Outbox, build

LOGIN = SmtpLogin("me@example.com", "secret")


def smtp_send(fake: FakeSmtpServer) -> list[str]:
    session = SmtpSession(
        Server("smtp.example.com", 465, "tls"), connection_factory=fake
    )
    return session.send(LOGIN, "me@example.com", ["bob@example.org"], b"Hi.\r\n")


def test_a_drop_while_the_server_takes_the_message_is_unclear() -> None:
    fake = FakeSmtpServer(data_failure=smtplib.SMTPServerDisconnected("gone"))
    with pytest.raises(OutcomeUnknownError) as raised:
        smtp_send(fake)
    assert raised.value.code == "provider_unavailable"


def test_a_failure_before_data_sent_nothing() -> None:
    fake = FakeSmtpServer(failure=OSError("refused"))
    with pytest.raises(ProviderUnavailableError) as raised:
        smtp_send(fake)
    assert not isinstance(raised.value, OutcomeUnknownError)


@pytest.mark.parametrize(
    ("error", "unclear"),
    [
        (httpx.ReadTimeout("slow"), True),
        (httpx.ReadError("cut"), True),
        (httpx.RemoteProtocolError("broken"), True),
        (httpx.ConnectError("refused"), False),
        (httpx.ConnectTimeout("slow"), False),
    ],
)
def test_an_http_failure_after_sending_is_unclear(
    error: httpx.HTTPError, unclear: bool
) -> None:
    found = unreachable(error, "api.example.org")
    assert isinstance(found, OutcomeUnknownError) is unclear
    assert found.code == "provider_unavailable"


@pytest.fixture
def box(messages: list[Message]) -> Outbox:
    return build(messages)


def unclear_once(box: Outbox, *, goes_out: bool) -> None:
    """The provider's next send ends unclear: having sent, or not."""
    provider = box.memory()
    real = provider.send
    calls = 0

    async def send(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        nonlocal calls
        calls += 1
        if calls > 1:
            return await real(raw, sender, recipients)
        if goes_out:
            await real(raw, sender, recipients)
        raise OutcomeUnknownError("no answer")

    provider.send = send  # type: ignore[method-assign]


def looks(monkeypatch: pytest.MonkeyPatch, *answers: bool | Exception) -> None:
    """The looks into the sent folder answer ``answers`` in turn, then
    find the message: the provider files its copy late."""
    left = list(answers)

    async def find_sent(self: queued.QueuedSend, job: OutboxJob) -> bool:
        answer = left.pop(0) if left else True
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(queued.QueuedSend, "find_sent", find_sent)


def feed(box: Outbox) -> list[tuple[str, str]]:
    changes = box.services.changes.after([box.account_id], 0, limit=50)
    return [(e.record.type, e.record.id) for e in changes]


def test_a_draft_gone_before_the_send_is_found_holds_nothing_up(
    box: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = create_account(
        box.services.accounts, ProviderType.MEMORY, "two@example.com"
    ).id
    looks(monkeypatch, False)
    unclear_once(box, goes_out=True)
    job = box.queue()
    box.round()
    asyncio.run(
        box.services.mailbox.outgoing.delete_draft(ADMIN, box.account_id, job.draft_id)
    )
    box.clock.tick(minutes=15)
    box.round()
    assert box.job(job.id).state == "sent"
    assert "message.sent" in [kind for kind, _ in feed(box)]
    later = box.queue(account_id=other)
    box.round()
    assert box.job(later.id).state == "sent" and len(box.sent(other)) == 1


def test_a_draft_that_cannot_be_deleted_keeps_the_send(
    box: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def away(self: Calls, account_id: str, draft_id: str) -> None:
        raise ProviderUnavailableError("away")

    looks(monkeypatch, False)
    unclear_once(box, goes_out=True)
    job = box.queue()
    box.round()
    monkeypatch.setattr(Calls, "delete_draft", away)
    box.clock.tick(minutes=15)
    box.round()
    assert box.job(job.id).state == "sent" and len(box.sent()) == 1
    assert box.drafts() == [job.draft_id]
    assert "message.sent" in [kind for kind, _ in feed(box)]


def test_a_look_that_fails_never_sends_again(
    box: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks(monkeypatch, False, ProviderUnavailableError("away"))
    unclear_once(box, goes_out=True)
    job = box.queue()
    box.round()
    box.clock.tick(minutes=15)
    box.round()
    waiting = box.job(job.id)
    assert (waiting.state, waiting.last_error) == ("queued", "provider_unavailable")
    assert waiting.unclear_since is not None
    assert len(box.sent()) == 1
    box.clock.tick(minutes=15)
    box.round()
    assert box.job(job.id).state == "sent" and len(box.sent()) == 1


@pytest.mark.parametrize(
    ("goes_out", "state", "code"),
    [(True, "sent", None), (False, "unknown", "forbidden")],
)
def test_an_unclear_send_is_looked_for_when_its_user_is_gone(
    box: Outbox,
    monkeypatch: pytest.MonkeyPatch,
    goes_out: bool,
    state: str,
    code: str | None,
) -> None:
    looks(monkeypatch, False, goes_out)
    unclear_once(box, goes_out=goes_out)
    job = box.queue()
    box.round()
    asyncio.run(box.services.users.delete_user(ADMIN, box.user_id))
    box.clock.tick(minutes=15)
    box.round()
    ended = box.job(job.id)
    assert (ended.state, ended.last_error) == (state, code)
    assert len(box.sent()) == int(goes_out)
    box.clock.tick(hours=1)
    box.round()
    assert len(box.sent()) == int(goes_out)


@pytest.mark.parametrize(
    ("goes_out", "state", "code"),
    [(True, "sent", None), (False, "unknown", "expired")],
)
def test_an_unclear_send_whose_time_is_up_is_looked_for(
    messages: list[Message],
    monkeypatch: pytest.MonkeyPatch,
    goes_out: bool,
    state: str,
    code: str | None,
) -> None:
    box = build(messages, hours=1)
    looks(monkeypatch, False, goes_out)
    unclear_once(box, goes_out=goes_out)
    job = box.queue()
    box.round()
    box.clock.tick(hours=2)
    box.round()
    ended = box.job(job.id)
    assert (ended.state, ended.last_error) == (state, code)
    assert len(box.sent()) == int(goes_out)


def test_no_cancel_ends_an_unclear_send_while_its_last_look_runs(
    messages: list[Message], monkeypatch: pytest.MonkeyPatch
) -> None:
    box = build(messages, hours=1)
    unclear_once(box, goes_out=True)
    jobs = box.services.mailbox.outgoing.jobs
    refused: list[str] = []
    answers = iter([False, True])

    async def find_sent(self: queued.QueuedSend, job: OutboxJob) -> bool:
        found = next(answers)
        if found:
            # The person cancels while the runner takes its last look.
            try:
                jobs.cancel_send(box.access, box.account_id, job.id)
            except ConflictError as exc:
                refused.append(exc.message)
        return found

    monkeypatch.setattr(queued.QueuedSend, "find_sent", find_sent)
    job = box.queue()
    box.round()
    box.clock.tick(hours=2)
    box.round()
    assert box.job(job.id).state == "sent"
    assert refused == ["the send is sending, not waiting"]
    assert [o for o, _ in box.outcomes() if o in sending.COUNTED] == ["sent"]


@pytest.mark.parametrize("goes_out", [True, False])
def test_an_unclear_send_counts_once_against_the_limit(
    box: Outbox, monkeypatch: pytest.MonkeyPatch, goes_out: bool
) -> None:
    looks(monkeypatch, False, goes_out)
    unclear_once(box, goes_out=goes_out)
    job = box.queue()
    box.round()
    box.clock.tick(minutes=15)
    box.round()
    assert box.job(job.id).state == "sent" and len(box.sent()) == 1
    counted = [o for o, _ in box.outcomes() if o in sending.COUNTED]
    assert counted == ["sent"]


def test_a_cancelled_unclear_send_ends_unknown_and_is_not_sent_again(
    box: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    looks(monkeypatch, False, False)
    unclear_once(box, goes_out=True)
    job = box.queue()
    box.round()
    jobs = box.services.mailbox.outgoing.jobs
    answered = jobs.cancel_send(box.access, box.account_id, job.id)
    ended = box.job(job.id)
    for found in (answered, ended):
        assert (found.state, found.last_error) == ("unknown", "cancelled_by_user")
    assert box.drafts() == [job.draft_id]
    kinds = [kind for kind, _ in feed(box)]
    assert "message.send_unknown" in kinds
    assert "message.send_cancelled" not in kinds
    assert ("unknown", "cancelled_by_user") in box.outcomes()
    assert [o for o, _ in box.outcomes() if o in sending.COUNTED] == ["unknown"]
    box.clock.tick(minutes=15)
    box.round()
    assert len(box.sent()) == 1


def test_an_unclear_send_found_in_the_sent_folder_went_out(box: Outbox) -> None:
    unclear_once(box, goes_out=True)
    job = box.queue()
    box.round()
    done = box.job(job.id)
    assert done.state == "sent" and len(box.sent()) == 1
    assert box.drafts() == []
    assert ("sent", None) in box.outcomes()
    box.clock.tick(hours=1)
    box.round()
    assert len(box.sent()) == 1


def test_an_unclear_send_not_found_is_sent_once_more_later(box: Outbox) -> None:
    unclear_once(box, goes_out=False)
    job = box.queue()
    box.round()
    waiting = box.job(job.id)
    assert (waiting.state, waiting.unclear_since) == ("queued", box.clock.now)
    assert waiting.due_at == box.clock.now + timedelta(minutes=15)
    box.clock.tick(minutes=14)
    box.round()
    assert box.sent() == []
    box.clock.tick(minutes=1)
    box.round()
    done = box.job(job.id)
    assert (done.state, done.unclear_since) == ("sent", None)
    assert len(box.sent()) == 1


def test_where_the_account_cannot_look_it_is_never_sent_again(
    box: Outbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cannot(_: object) -> None:
        raise NotSupportedError("no look")

    monkeypatch.setattr(queued, "finds_sent", cannot)
    unclear_once(box, goes_out=False)
    job = box.queue()
    box.round()
    ended = box.job(job.id)
    assert (ended.state, ended.last_error) == ("unknown", "provider_unavailable")
    assert box.drafts() == [job.draft_id]
    assert ("unknown", "provider_unavailable") in box.outcomes()
    changes = box.services.changes.after([box.account_id], 0, limit=50)
    assert ("message.send_unknown", job.id) in [
        (e.record.type, e.record.id) for e in changes
    ]
    box.clock.tick(hours=1)
    box.round()
    assert box.sent() == []


def test_a_job_sending_when_the_service_stopped_is_looked_into(
    box: Outbox,
) -> None:
    job = box.queue()
    jobs = box.services.mailbox.outgoing.outbox.jobs
    jobs.update(job.model_copy(update={"state": "sending"}), was="queued")
    asyncio.run(box.runner.recover())
    waiting = box.job(job.id)
    assert (waiting.state, waiting.last_error) == ("queued", "interrupted")
    box.round()
    assert box.sent() == []
    box.clock.tick(minutes=15)
    box.round()
    assert box.job(job.id).state == "sent" and len(box.sent()) == 1


def test_a_direct_send_with_a_lost_answer_keeps_the_time_asked_for(
    box: Outbox,
) -> None:
    """The job looks first, and not before the mail is due anyway."""
    job = box.queue(days=2)
    unclear_once(box, goes_out=False)
    outgoing = box.services.mailbox.outgoing
    with pytest.raises(OutcomeUnknownError):
        asyncio.run(outgoing.send_draft(box.access, box.account_id, job.draft_id))
    waiting = box.job(job.id)
    assert (waiting.state, waiting.due_at) == ("queued", job.due_at)
    assert waiting.last_error == OutcomeUnknownError("").code
    assert waiting.unclear_since is not None
    box.clock.tick(minutes=16)
    box.round()
    assert box.sent() == []
    box.clock.tick(days=2)
    box.round()
    assert box.job(job.id).state == "sent" and len(box.sent()) == 1
