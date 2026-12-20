"""What a call with an API token costs the storage: the token, its user
and the roles in one transaction, and the note of its use a second one
only when it is due."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa

from benethos_mailbox_service.assembly import Services, build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import Database

from ..clocks import Clock
from ..conftest import ADMIN, CHEAP
from ..schema_helpers import engine

SOURCE = "203.0.113.7"


@pytest.fixture
def on_sqlite(tmp_path: Path, clock: Clock) -> Iterator[Services]:
    settings = Settings(storage="sqlite", data_dir=tmp_path, sync_interval=0)
    services = build_services(settings, password_hasher=CHEAP, clock=clock)
    yield services
    services.close()


def _begun(db: Database, call: Callable[[], None]) -> int:
    """How many outermost transactions ``call`` opens on ``db``."""
    begun: list[sa.Connection] = []
    listener = begun.append
    sa.event.listen(engine(db), "begin", listener)
    try:
        call()
    finally:
        sa.event.remove(engine(db), "begin", listener)
    return len(begun)


def test_a_call_with_a_token_opens_one_transaction(
    on_sqlite: Services, clock: Clock
) -> None:
    db = on_sqlite.repositories.store
    assert isinstance(db, Database)
    user = on_sqlite.users.create_user(ADMIN, "reader", [], [], service=["metrics"])
    plain = on_sqlite.auth.issue_token(user.id, "laptop").plain

    def call() -> None:
        assert on_sqlite.auth.authenticate(plain, source=SOURCE).user_id == user.id

    # The first call notes the use, a second transaction.
    assert _begun(db, call) == 2
    clock.tick(seconds=10)
    assert _begun(db, call) == 1
    clock.tick(seconds=20)
    assert _begun(db, call) == 2
