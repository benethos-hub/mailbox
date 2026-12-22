"""Grants an earlier version stored and the rules of this one refuse: the
entry is left out, never so that the grant gives more, and nobody else is
locked out by it. The log names whose grants are read in part, once."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from benethos_mailbox_service.assembly import build_services
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.data.storage.grants import GrantReader

from ...conftest import ADMIN

FULL: dict[str, Any] = {
    "accounts": ["acc_1"],
    "allow": ["send"],
    "recipients": ["boss@example.org"],
    "max_sends_per_day": 5,
    "folders": ["inbox"],
    "expires_at": None,
}
BROKEN = "bo\x07ss@example.org"


def _read(**changed: Any) -> list[Grant]:
    reader = GrantReader()
    return reader.read("user", "usr_1", json.dumps([{**FULL, **changed}]))


def test_a_refused_recipient_is_left_out_and_the_others_stay() -> None:
    [grant] = _read(recipients=[BROKEN, "anna@example.org"])
    assert grant.recipients == ["anna@example.org"]


def test_without_a_recipient_left_the_grant_sends_to_nobody_not_to_anyone() -> None:
    [grant] = _read(recipients=[BROKEN])
    assert grant.recipients == []


def test_without_a_folder_left_the_grant_is_left_out_as_a_whole() -> None:
    assert _read(folders=[""]) == []
    [grant] = _read(folders=["", "inbox"])
    assert grant.folders == ["inbox"]


def test_a_limit_that_cannot_be_read_is_not_taken_for_none() -> None:
    assert _read(max_sends_per_day=0) == []
    assert _read(expires_at="soon") == []


def test_a_list_past_its_length_is_cut() -> None:
    [grant] = _read(accounts=[f"acc_{n}" for n in range(1001)])
    assert len(grant.accounts) == 1000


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
