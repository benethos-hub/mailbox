"""A send a connected app queued in the outbox: it goes out as its user
while that user could make the connection now, and ends as the job of a
revoked token does once it could not. Jobs of a token and of the UI are
not touched by it."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.data.models import Message, SentMessage
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.errors import (
    MailboxServiceError,
    OutcomeUnknownError,
    ProviderUnavailableError,
)

from .outbox_helpers import Outbox, build


class Factor:
    """Whether the user holds a second factor."""

    def __init__(self) -> None:
        self.held = True

    def has(self, user_id: str) -> bool:
        return self.held


@pytest.fixture
def factor() -> Factor:
    return Factor()


@pytest.fixture
def connected(messages: list[Message], factor: Factor) -> Outbox:
    """The outbox, its user able to connect: a sign-in to the UI with a
    password and a second factor."""
    box = build(messages)
    users = box.services.repositories.users
    users.save(users.get(box.user_id).model_copy(update={"ui_sign_in": True}))
    box.services.auth.passwords.keep(box.user_id, "hashed", must_change=False)
    assert box.services.auth.factors is not None
    box.services.auth.factors.has = factor.has  # type: ignore[method-assign]
    return box


def through_connection(box: Outbox, app_id: str = "app-1") -> Access:
    access = box.services.auth.connected.access(box.user_id, "connect:" + app_id)
    assert access is not None
    return access


def test_a_job_of_a_connection_goes_out_as_its_user(connected: Outbox) -> None:
    connected.access = through_connection(connected)
    job = connected.queue()
    assert job.credential_id == "connect:app-1"
    connected.round()
    assert connected.job(job.id).state == "sent"


def test_a_job_whose_user_lost_the_second_factor_does_not_go_out(
    connected: Outbox, factor: Factor
) -> None:
    connected.access = through_connection(connected)
    job = connected.queue()
    factor.held = False
    connected.round()
    ended = connected.job(job.id)
    assert (ended.state, ended.last_error) == ("failed", "forbidden")
    assert connected.sent() == []


def test_jobs_of_a_token_and_of_the_ui_are_not_touched(
    connected: Outbox, factor: Factor
) -> None:
    auth = connected.services.auth
    issued = auth.issue_token(connected.user_id, "script")
    token = auth.token_access(issued.token.id, "a test")
    assert token is not None
    connected.access = token
    by_token = connected.queue()
    ui = auth.access_of(connected.user_id)
    assert ui is not None
    connected.access = ui
    by_ui = connected.queue(seconds=1)
    factor.held = False
    connected.clock.tick(seconds=1)
    connected.round()
    connected.round()
    assert connected.job(by_token.id).state == "sent"
    assert connected.job(by_ui.id).state == "sent"


def test_an_ended_connection_cancels_what_it_left_waiting(connected: Outbox) -> None:
    auth = connected.services.auth
    connected.access = through_connection(connected)
    first = connected.queue()
    connected.access = through_connection(connected, "app-2")
    other = connected.queue(seconds=1)
    ui = auth.access_of(connected.user_id)
    assert ui is not None
    connected.access = ui
    by_ui = connected.queue(seconds=2)
    jobs = connected.services.mailbox.outgoing.jobs
    assert jobs.cancel_connection("usr_other", "connect:app-1") == 0
    assert jobs.cancel_connection(connected.user_id, "connect:app-1") == 1
    ended = connected.job(first.id)
    assert (ended.state, ended.last_error) == ("cancelled", "cancelled_by_user")
    assert connected.job(other.id).state == "queued"
    # Every connection of the user, as when the user is deleted.
    assert jobs.cancel_connection(connected.user_id) == 1
    assert connected.job(other.id).state == "cancelled"
    assert connected.job(by_ui.id).state == "queued"


def ended_during_the_attempt(box: Outbox, error: MailboxServiceError) -> None:
    """The provider's first send ends the connection while the job is in
    its attempt, then raises ``error``. Later sends go out."""
    provider = box.memory()
    real = provider.send
    jobs = box.services.mailbox.outgoing.jobs
    calls: list[int] = []

    async def send(raw: bytes, sender: str, recipients: list[str]) -> SentMessage:
        if not calls:
            calls.append(1)
            assert jobs.cancel_connection(box.user_id, "connect:app-1") == 0
            raise error
        return await real(raw, sender, recipients)

    provider.send = send  # type: ignore[method-assign]


def test_a_send_in_its_attempt_when_the_connection_ends_goes_no_more(
    connected: Outbox,
) -> None:
    connected.access = through_connection(connected)
    job = connected.queue()
    ended_during_the_attempt(connected, ProviderUnavailableError("away"))
    connected.round()
    ended = connected.job(job.id)
    assert (ended.state, ended.last_error) == ("cancelled", "cancelled_by_user")
    connected.clock.tick(seconds=61)
    connected.round()
    assert connected.sent() == []
    outcomes = connected.outcomes()
    assert outcomes.count(("cancelled", "cancelled_by_user")) == 1
    assert ("sent", None) not in outcomes


def test_an_unclear_send_when_the_connection_ends_ends_unknown(
    connected: Outbox,
) -> None:
    connected.access = through_connection(connected)
    job = connected.queue()
    ended_during_the_attempt(connected, OutcomeUnknownError("lost"))
    connected.round()
    assert connected.job(job.id).state == "unknown"
    connected.clock.tick(minutes=30)
    connected.round()
    assert connected.sent() == []
