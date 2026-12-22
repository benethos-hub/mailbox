"""A stored grant a later version refuses, from the database file up to the
list of the users: nobody is locked out by it, and the log says it once."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_service.assembly import build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant

from ..conftest import ADMIN

FULL: dict[str, Any] = {
    "accounts": ["acc_1"],
    "allow": ["send"],
    "recipients": ["boss@example.org"],
}
BROKEN = "bo\x07ss@example.org"


def test_one_users_grants_lock_out_nobody_and_are_told_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    services = build_services(Settings(storage="sqlite", data_dir=tmp_path))
    user = services.users.create_user(ADMIN, "old", [], [Grant(**FULL)])
    other = services.users.create_user(ADMIN, "other", [], [])
    assert services.store is not None
    stored = json.dumps([{**FULL, "recipients": [BROKEN]}])
    with services.store.connected() as conn:
        conn.exec_driver_sql(
            "UPDATE users SET grants = ? WHERE id = ?", (stored, user.id)
        )
    with caplog.at_level(logging.WARNING):
        for _ in range(2):
            listed = services.users.list_users(ADMIN)
            assert [u.id for u in listed] == [user.id, other.id]
    assert listed[0].grants[0].recipients == []
    said = [r.getMessage() for r in caplog.records if "stored grants" in r.getMessage()]
    assert len(said) == 1
    assert user.id in said[0] and "example.org" not in said[0]
    services.close()
