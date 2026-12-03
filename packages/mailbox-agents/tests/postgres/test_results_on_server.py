"""The result of another agent read from its state on a server, with a
role that may only read it, as the actor handover reads it."""

from __future__ import annotations

from contextlib import ExitStack
from datetime import UTC, datetime

from benethos_mailbox_agents.records import Decision, MessageRef, StepResult
from benethos_mailbox_agents.store import NOT_DECIDED, Store, result_of
from benethos_mailbox_agents.store import instances as sources

from ..postgres_helpers import instance, reading_role

NOW = datetime.now(UTC)
REF = MessageRef(account_id="acc1", message_id="m1")


def test_a_result_is_read_from_a_state_on_a_server() -> None:
    with ExitStack() as held:
        reader, login = held.enter_context(reading_role())
        server = held.enter_context(instance())
        with Store.open_server(server, readers=(reader,)) as store:
            store.add_step(
                REF,
                StepResult(
                    step="decision",
                    prompt_version="v1-card-message",
                    result=Decision(
                        label="asks", source="baseline", fields={"deadline": "Freitag"}
                    ).model_dump(mode="json"),
                    at=NOW,
                ),
                "alias",
            )
        [found] = [
            item
            for item in sources.Servers((login,)).found()
            if item.name == server.database
        ]

        told = result_of(found, "summarizing", REF)
        other = result_of(
            found, "summarizing", MessageRef(account_id="acc1", message_id="m2")
        )

        assert told.told is not None
        assert (told.told.label, told.told.fields) == ("asks", {"deadline": "Freitag"})
        assert other.missing == NOT_DECIDED
