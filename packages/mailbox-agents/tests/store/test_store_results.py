"""The result of another agent on one message, read from its state file:
the newest decision told as a peer is told it, or missing with a code."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from benethos_mailbox_agents.errors import ConfigError
from benethos_mailbox_agents.records import (
    LABEL,
    Classified,
    Decision,
    Evidence,
    MessageRef,
    StepResult,
)
from benethos_mailbox_agents.store import (
    NO_INSTANCE,
    NOT_DECIDED,
    NOT_READABLE,
    SCHEMA_VERSION,
    Files,
    Instance,
    Results,
    Store,
    result_of,
)
from benethos_mailbox_agents.store import instances as sources
from benethos_mailbox_agents.store import results as reading

from ..agents_helpers import profile

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
REF = MessageRef(account_id="acc1", message_id="m1")
OTHER = MessageRef(account_id="acc1", message_id="m2")


def _decided(path: Path, ref: MessageRef, decision: Decision, at: datetime) -> None:
    with Store.open(path) as store:
        store.add_step(
            ref,
            StepResult(
                step="decision",
                prompt_version="v1-card-message",
                result=decision.model_dump(mode="json"),
                at=at,
            ),
            "alias",
        )


def _found(tmp_path: Path, name: str) -> Instance | None:
    return next((i for i in sources.found(tmp_path) if i.name == name), None)


def test_the_newest_decision_is_told_with_its_fields(tmp_path: Path) -> None:
    older = Decision(label="informs", source="baseline")
    newer = Decision(
        label="asks",
        source="model",
        fields={"gist": "Ein Angebot", "deadline": "Freitag"},
        evidence=(
            Evidence(field=LABEL, value="asks", quote="Bitte", found=True),
            Evidence(field="gist", value="Ein Angebot", quote="Angebot", found=True),
            Evidence(field="amount", value="12 EUR", quote="zwölf", found=False),
        ),
        details={"why": "kept apart"},
    )
    _decided(tmp_path / "summarizing.db", REF, older, NOW)
    _decided(tmp_path / "summarizing.db", REF, newer, NOW + timedelta(minutes=1))

    found = result_of(_found(tmp_path, "summarizing"), "summarizing", REF)

    assert found.missing is None
    assert found.told == Classified(
        agent="summarizing",
        version="v1-card-message",
        label="asks",
        source="model",
        fields={"gist": "Ein Angebot", "deadline": "Freitag"},
        found={LABEL: True, "gist": True, "deadline": True},
    )


def test_two_states_each_tell_their_own(tmp_path: Path) -> None:
    _decided(
        tmp_path / "categorization-bookkeeping.db",
        REF,
        Decision(label="Invoice", source="baseline", fields={"kind": "Invoice"}),
        NOW,
    )
    _decided(
        tmp_path / "summarizing.db",
        REF,
        Decision(label="informs", source="baseline", refused="label_not_found"),
        NOW,
    )

    booked = result_of(
        _found(tmp_path, "categorization-bookkeeping"),
        "categorization/bookkeeping",
        REF,
    )
    summed = result_of(_found(tmp_path, "summarizing"), "summarizing", REF)

    assert booked.told is not None and booked.told.fields == {"kind": "Invoice"}
    assert booked.told.agent == "categorization/bookkeeping"
    assert summed.told is not None and summed.told.refused == "label_not_found"


def test_what_is_missing_says_why(tmp_path: Path) -> None:
    _decided(
        tmp_path / "summarizing.db",
        OTHER,
        Decision(label="asks", source="baseline"),
        NOW,
    )
    (tmp_path / "broken.db").write_bytes(b"no state file at all")

    assert result_of(None, "handover", REF).missing == NO_INSTANCE
    assert result_of(_found(tmp_path, "summarizing"), "summarizing", REF).missing == (
        NOT_DECIDED
    )
    assert result_of(_found(tmp_path, "broken"), "broken", REF).missing == "state_file"


def _stored(path: Path, ref: MessageRef, result: dict[str, object]) -> None:
    """A decision as another version of the agent may store it."""
    with Store.open(path) as store:
        store.add_step(
            ref,
            StepResult(step="decision", prompt_version="v9", result=result, at=NOW),
            "alias",
        )


def test_a_decision_of_another_shape_is_not_readable(tmp_path: Path) -> None:
    path = tmp_path / "summarizing.db"
    _stored(path, REF, {"label": "asks", "source": "model", "mood": "calm"})

    found = result_of(_found(tmp_path, "summarizing"), "summarizing", REF)

    assert (found.told, found.missing) == (None, NOT_READABLE)


def test_a_state_of_another_schema_is_missing(tmp_path: Path) -> None:
    path = tmp_path / "summarizing.db"
    _decided(path, REF, Decision(label="asks", source="baseline"), NOW)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "UPDATE meta SET value = ? WHERE key = 'schema_version'",
            (str(SCHEMA_VERSION + 1),),
        )

    found = result_of(_found(tmp_path, "summarizing"), "summarizing", REF)

    assert (found.told, found.missing) == (None, ConfigError.code)


def _named(path: Path, agent: str, instance: str | None) -> None:
    with Store.open(path) as store:
        store.set_profile(
            profile(NOW).model_copy(update={"agent": agent, "instance": instance})
        )


def test_an_instance_is_found_by_the_agent_its_state_names(tmp_path: Path) -> None:
    # Named as the operator likes: the profile names the agent.
    folder = tmp_path / "books"
    folder.mkdir()
    _decided(
        folder / "state.db", REF, Decision(label="Invoice", source="baseline"), NOW
    )
    _named(folder / "state.db", "categorization", "bookkeeping")
    _decided(tmp_path / "anon.db", REF, Decision(label="x", source="baseline"), NOW)

    found = Results([Files(tmp_path)])

    booked = found.result("categorization/bookkeeping", REF)
    assert booked.told is not None and booked.told.label == "Invoice"
    assert found.result("categorization", REF).missing == NO_INSTANCE


def test_an_instance_started_later_is_found_after_a_while(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = [1000.0]
    monkeypatch.setattr(reading.time, "monotonic", lambda: clock[0])
    found = Results([Files(tmp_path)])
    assert found.result("summarizing", REF).missing == NO_INSTANCE
    _decided(
        tmp_path / "summarizing.db", REF, Decision(label="asks", source="baseline"), NOW
    )
    _named(tmp_path / "summarizing.db", "summarizing", None)

    assert found.result("summarizing", REF).missing == NO_INSTANCE
    clock[0] += reading.FRESH + 1
    assert found.result("summarizing", REF).told is not None
