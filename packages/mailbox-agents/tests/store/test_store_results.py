"""The result of another agent on one message, read from its state file:
the newest decision told as a peer is told it, or missing with a code."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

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
    SCHEMA_VERSION,
    Instance,
    Store,
    result_of,
)
from benethos_mailbox_agents.store import instances as sources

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
