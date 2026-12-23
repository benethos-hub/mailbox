"""``storage move`` on the server: a filled state file goes into the
database of the instance, every table with the same rows, and the agent
starts on it. A database that holds the state already is refused, and so
is a file a running agent holds."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from benethos_mailbox_agents.cli import main
from benethos_mailbox_agents.records import MessageRef, StepResult
from benethos_mailbox_agents.settings import PREFIX
from benethos_mailbox_agents.store import SCHEMA_VERSION, Example, Store, path_for
from benethos_mailbox_common.storage.server_place import Server

from ..postgres_helpers import instance, settings_at

NOW = datetime(2026, 11, 27, 9, 0, tzinfo=UTC)
# An example with its vector, which moves as every other row.
EXAMPLE = Example(
    ref=MessageRef(account_id="acc", message_id="m0"),
    thread_id=None,
    space="topic:4f2a",
    model="embedder-4b/512",
    value="Invoice",
    vector=(0.5, -0.25, 0.125),
    at=NOW,
)


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Server]:
    """The settings of a state file of counting and of a database of its
    own on the server, as a move takes them."""
    with instance() as found:
        monkeypatch.setenv(f"{PREFIX}DATA_DIR", str(tmp_path / "data"))
        settings_at(monkeypatch, found, tmp_path)
        yield found


def _filled(tmp_path: Path) -> Path:
    path = path_for(tmp_path / "data", "counting")
    with Store.open(path) as store:
        for n in range(3):
            ref = MessageRef(account_id="acc", message_id=f"m{n}")
            store.enqueue(ref, NOW)
            store.add_step(
                ref, StepResult(step="decision", result={"n": n}, at=NOW), "alias"
            )
        store.set_state(MessageRef(account_id="acc", message_id="m0"), "done", NOW)
        store.add_example(EXAMPLE)
        _act(store, MessageRef(account_id="acc", message_id="m0"))
    return path


def _act(store: Store, ref: MessageRef) -> int:
    return store.add_action(
        ref,
        action="set_keyword",
        argument="Invoice",
        before=None,
        stage="decision",
        executed=True,
        now=NOW,
    )


def _move(*more: str) -> int:
    return main(["storage", "move", "--agent", "counting", *more])


def test_a_filled_file_moves_and_the_agent_starts_on_it(
    server: Server, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _filled(tmp_path)
    with Store.open(path, read_only=True) as before:
        counts = before.counts()

    assert _move("--check") == 0
    assert "Nothing was written" in capsys.readouterr().out
    assert _move() == 0

    said = capsys.readouterr().out
    assert f"to the database {server.database}" in said
    assert "compared table by table" in said
    with Store.open_server(server) as moved:
        assert moved.counts() == counts
        assert len(moved.due(NOW, 10)) == 2
        assert moved.examples(EXAMPLE.space, EXAMPLE.model) == [EXAMPLE]


def test_a_database_that_holds_the_state_is_refused(
    server: Server, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _filled(tmp_path)
    assert _move() == 0
    capsys.readouterr()

    assert _move() == 1
    assert "holds tables" in capsys.readouterr().err


def test_a_file_a_running_agent_holds_is_refused(
    server: Server, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with Store.open(_filled(tmp_path)):
        assert _move() == 1

    assert "running on this database: stop it first" in capsys.readouterr().err


def test_the_moved_state_counts_on_after_its_rows(
    server: Server, tmp_path: Path
) -> None:
    """A row added after the move takes a number no moved row holds. A
    state on a server keeps no calls of the model, so ``calls`` is not
    here."""
    _filled(tmp_path)
    assert _move() == 0

    ref = MessageRef(account_id="acc", message_id="m3")
    with Store.open_server(server) as moved:
        moved.enqueue(ref, NOW)
        moved.add_step(
            ref, StepResult(step="decision", result={"n": 3}, at=NOW), "alias"
        )
        assert _act(moved, ref) == 2
        moved.add_example(replace(EXAMPLE, ref=ref))
        assert [s.result for s in moved.steps(ref)] == [{"n": 3}]
        assert moved.count_examples() == 2


def _as_moved_before_the_fix(server: Server) -> None:
    """The state as a move before schema 11 left it: each counting key at
    its start, the schema at 10."""
    import psycopg

    with psycopg.connect(
        host=server.host,
        port=server.port,
        user=server.role,
        password=server.password,
        dbname=server.database,
    ) as conn:
        for table in ("steps", "actions", "calls", "examples"):
            conn.execute(
                "SELECT setval(pg_get_serial_sequence(%s, 'id'), 1, false)", (table,)
            )
        # What a later revision adds is not there yet in schema 10.
        conn.execute("ALTER TABLE cursor DROP COLUMN accounts")
        conn.execute("UPDATE meta SET value = '10' WHERE key = 'schema_version'")
        conn.execute("UPDATE alembic_version SET version_num = '0010'")


def test_a_state_moved_before_schema_11_counts_on_after_it(
    server: Server, tmp_path: Path
) -> None:
    _filled(tmp_path)
    assert _move() == 0
    _as_moved_before_the_fix(server)

    ref = MessageRef(account_id="acc", message_id="m3")
    with Store.open_server(server) as moved:
        assert moved.version == SCHEMA_VERSION
        moved.enqueue(ref, NOW)
        moved.add_step(
            ref, StepResult(step="decision", result={"n": 3}, at=NOW), "alias"
        )
        assert _act(moved, ref) == 2
        assert [s.result for s in moved.steps(ref)] == [{"n": 3}]
