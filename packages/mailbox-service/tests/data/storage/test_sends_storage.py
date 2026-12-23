"""The repository of the audit of sends: a record settled by its id, and
the records of direct sends left in progress. One contract, the same
tests for every store."""

from __future__ import annotations

from datetime import UTC, datetime

from benethos_mailbox_service.data.models import SendFilter, SendOutcome, SendRecord
from benethos_mailbox_service.data.storage import Repositories, SendLogRepository

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def record(name: str, outcome: SendOutcome, job_id: str | None = None) -> SendRecord:
    return SendRecord(
        id=f"snd_{name}",
        created_at=NOW,
        user_id="usr_1",
        credential_id=None,
        account_id="acc_1",
        operation="send_message",
        recipients=["b@example.org"],
        outcome=outcome,
        message_id_header=f"<{name}@example.org>",
        outbox_job_id=job_id,
    )


def stored(store: SendLogRepository) -> dict[str, SendRecord]:
    return {r.id: r for r in store.list("acc_1", limit=10, before=None)}


def test_a_record_is_settled_by_its_id(repositories: Repositories) -> None:
    store = repositories.sends
    store.add(record("a", "sending"))
    store.add(record("b", "sending"))
    assert store.settle(
        "snd_a",
        outcome="sent",
        error=None,
        refused=["c@example.org"],
        message_id_header="<a@example.org>",
    )
    assert store.settle(
        "snd_b",
        outcome="failed",
        error="provider_error",
        refused=[],
        message_id_header="<b@example.org>",
    )
    found = stored(store)
    assert (found["snd_a"].outcome, found["snd_a"].error) == ("sent", None)
    assert found["snd_a"].refused == ["c@example.org"]
    assert found["snd_a"].message_id_header == "<a@example.org>"
    assert (found["snd_b"].outcome, found["snd_b"].error) == (
        "failed",
        "provider_error",
    )
    # A record that failed keeps its Message-ID.
    assert found["snd_b"].message_id_header == "<b@example.org>"


def test_settling_a_record_that_is_gone_changes_nothing(
    repositories: Repositories,
) -> None:
    store = repositories.sends
    store.add(record("a", "sending"))
    assert not store.settle(
        "snd_gone", outcome="sent", error=None, refused=[], message_id_header=None
    )
    assert stored(store)["snd_a"].outcome == "sending"


def test_the_direct_sends_left_in_progress_are_settled(
    repositories: Repositories,
) -> None:
    store = repositories.sends
    store.add(record("left", "sending"))
    store.add(record("also", "sending"))
    store.add(record("job", "sending", job_id="obx_1"))
    store.add(record("done", "sent"))
    assert store.settle_left("sending", "unknown", "interrupted") == 2
    found = stored(store)
    for name in ("snd_left", "snd_also"):
        assert (found[name].outcome, found[name].error) == ("unknown", "interrupted")
        assert found[name].message_id_header is not None
    assert found["snd_job"].outcome == "sending"
    assert (found["snd_done"].outcome, found["snd_done"].error) == ("sent", None)
    assert store.settle_left("sending", "unknown", "interrupted") == 0


def test_a_recipient_with_a_line_break_finds_nothing(
    repositories: Repositories,
) -> None:
    """No address holds one. A record without recipients is no answer to
    it either."""
    store = repositories.sends
    store.add(record("a", "sent"))
    store.add(record("b", "sent").model_copy(update={"recipients": []}))
    matching = SendFilter(recipient="a\nb")
    assert store.list("acc_1", limit=10, before=None, matching=matching) == []
