"""The sentences of the page Settings: one for each setting it changes, and
each says what holds."""

from __future__ import annotations

import pytest

from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.settings import Change
from benethos_mailbox_service.domain.settings.register import CHANGEABLE, STEPS
from benethos_mailbox_service.web.pages.settings_words import (
    ADDRESSES,
    AFTER,
    LOST,
    OFF,
    ON,
    after,
    after_change,
    value_words,
)


def test_every_setting_changed_on_the_page_has_its_sentence() -> None:
    in_a_step = {name for names in STEPS.values() for name in names}
    assert set(AFTER) == CHANGEABLE - in_a_step
    for some in (ON, OFF, LOST, ADDRESSES):
        assert set(some) <= set(AFTER)


def test_no_sentence_offers_a_value_the_setting_refuses() -> None:
    for name, said in AFTER.items():
        if "0 switches" in said or "0 keeps" in said:
            taken = Settings.model_validate({"storage": "memory", name: 0})
            assert getattr(taken, name) == 0, name


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (Change("changes_days", 7, 3), "Now 3 days. A shorter time removes"),
        (Change("audit_days", 7, 0), "Now every record is kept."),
        (Change("sync_idle", True, False), "The watchers end within seconds"),
        (Change("sync_idle", False, True), "The next round starts the watchers."),
        (Change("connect_second_factor", False, True), "Users without a second"),
        (Change("connect_second_factor", True, False), "It applies from the next"),
        (Change("providers", ["imap", "jmap"], ["imap"]), "Accounts connected before"),
        (Change("providers", ["imap"], ["imap", "jmap"]), "It applies from the next"),
        (Change("connect_resources", ["a"], []), "Tokens for it are refused"),
        (Change("connect_resources", None, ["a"]), "It applies from the next request."),
        (Change("thread_messages", 1, 2), "It applies from the next request."),
    ],
)
def test_a_change_says_what_it_ends(change: Change, says: str) -> None:
    assert after_change(change).startswith(says)


def test_zero_keeps_the_audit_alone() -> None:
    assert "0 keeps every record" in after("audit_days")
    assert "0 keeps" not in after("changes_days")


@pytest.mark.parametrize(
    ("value", "words"),
    [
        (None, "—"),
        (True, "yes"),
        (False, "no"),
        (8.0, "8"),
        (0.5, "0.5"),
        (3, "3"),
        ("info", "info"),
        (["a", "b"], "a, b"),
        ([], "none"),
    ],
)
def test_a_value_in_words(value: object, words: str) -> None:
    assert value_words(value) == words
