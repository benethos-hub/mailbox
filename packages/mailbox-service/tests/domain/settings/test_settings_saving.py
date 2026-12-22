"""The settings of the page saved at once: every change of one save
written in one step after one proof, a record for each, nothing written
while a value is refused or the proof is wrong."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.domain.auth import Proof
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.domain.settings import Edits
from benethos_mailbox_service.errors import BadRequestError

from ...conftest import ADMIN, UI_PASSWORD, browser_admin

HOST = "app.example.org"


def _admin(services: Services) -> Access:
    services.settings.live.take_once()
    name, _ = browser_admin(services)
    user = services.auth.user_named(name)
    assert user is not None
    access = services.auth.access_of(user.id)
    assert access is not None
    return access


def _flipped(services: Services, name: str) -> dict[str, Any]:
    """The yes or no of ``name`` the other way."""
    return {name: not getattr(services.settings.live.current(), name)}


def _save(services: Services, access: Access, edits: Edits, password: str) -> int:
    return asyncio.run(services.settings.save(access, edits, Proof(password)))


def _records(services: Services) -> list[str]:
    """The records of the audit, the newest first."""
    items = services.audit.list_activity(ADMIN, limit=50).items
    return [item.model_dump_json() for item in items]


def _changed(services: Services) -> list[str]:
    return [r for r in _records(services) if "setting_changed" in r]


def test_several_changes_are_written_in_one_step_with_one_proof(
    services: Services,
) -> None:
    access = _admin(services)
    live = services.settings.live
    loopback = live.current().connect_loopback
    hosts = [*live.current().connect_redirect_hosts, HOST]
    _save(
        services,
        access,
        Edits({"rate_limit_per_minute": "0"}),
        UI_PASSWORD,
    )
    edits = Edits(
        {
            **_flipped(services, "connect_loopback"),
            "session_idle_hours": "0.5",
            "connect_redirect_hosts": hosts,
        },
        # At its default already, the level is no change.
        ("rate_limit_per_minute", "log_level"),
    )
    before = len(_changed(services))
    assert _save(services, access, edits, UI_PASSWORD) == 4
    now = live.current()
    assert now.connect_loopback is not loopback
    assert now.session_idle_hours == 0.5
    assert now.connect_redirect_hosts == hosts
    assert now.rate_limit_per_minute == live.start.rate_limit_per_minute
    records = _changed(services)
    assert len(records) == before + 4
    newest = records[:4]
    assert sum("back to its default" in r for r in newest) == 1
    assert all("rate_limit_per_minute" in r for r in newest if "back to its" in r)


def test_a_refused_value_among_good_ones_writes_nothing(services: Services) -> None:
    access = _admin(services)
    live = services.settings.live
    loopback = live.current().connect_loopback
    before = len(_changed(services))
    edits = Edits(
        {
            **_flipped(services, "connect_loopback"),
            "session_idle_hours": "",
            "log_level": "loud",
        }
    )
    review = services.settings.review(access, edits)
    assert review.refused == {
        "session_idle_hours": "a number is not empty",
        "log_level": "one of critical, error, warning, info, debug, trace",
    }
    with pytest.raises(BadRequestError, match="a number is not empty"):
        _save(services, access, edits, UI_PASSWORD)
    assert live.current().connect_loopback is loopback
    assert len(_changed(services)) == before


def test_a_number_outside_its_bounds_is_refused_at_its_field(
    services: Services,
) -> None:
    access = _admin(services)
    edits = Edits(
        {
            "sessions_per_user": "0",
            "sign_in_failures": "2.5",
            "session_idle_hours": "-1",
        }
    )
    review = services.settings.review(access, edits)
    assert review.refused == {
        "sessions_per_user": "a whole number, at least 1, at most 1000000",
        "sign_in_failures": "a whole number, at least 1, at most 1000000",
        "session_idle_hours": "a number above 0, at most 87600",
    }
    assert review.whole is None
    # A whole number typed with ".0" is taken as that number.
    # The checks of the start read 1e3 as no whole number.
    typed = Edits({"sessions_per_user": "1e3"})
    assert "a whole number" in str(services.settings.review(access, typed).refused)
    whole = Edits({"sessions_per_user": "3.0"})
    assert services.settings.review(access, whole).values == {"sessions_per_user": "3"}


def test_a_wrong_proof_writes_nothing_and_counts(services: Services) -> None:
    access = _admin(services)
    live = services.settings.live
    loopback = live.current().connect_loopback
    edits = Edits({**_flipped(services, "connect_loopback"), "session_idle_hours": "2"})
    for password in ("", "wrong"):
        with pytest.raises(BadRequestError, match="the password is not right"):
            _save(services, access, edits, password)
    assert live.current().connect_loopback is loopback
    assert live.current().session_idle_hours == 8
    # One wrong password counted per save, not one per change.
    assert sum("typed a wrong password" in r for r in _records(services)) == 2


def test_two_values_that_hold_together_are_checked_as_a_whole(
    services: Services,
) -> None:
    access = _admin(services)
    live = services.settings.live
    alone = Edits({"webhook_longest_retry": "10"})
    review = services.settings.review(access, alone)
    assert review.whole is not None
    # Each setting by its label, as the page shows it.
    assert review.whole == (
        '"Seconds between retries at most" must not be shorter than '
        '"Seconds before the first retry of a post"'
    )
    together = Edits({**alone.values, "webhook_first_retry": "5"})
    assert _save(services, access, together, UI_PASSWORD) == 2
    assert live.current().webhook_longest_retry == 10


def test_an_entry_typed_twice_is_refused(services: Services) -> None:
    access = _admin(services)
    twice = Edits({"connect_redirect_hosts": [HOST, HOST]})
    review = services.settings.review(access, twice)
    assert review.refused == {"connect_redirect_hosts": f"{HOST} stands twice"}


def test_a_save_without_a_change_asks_nothing(services: Services) -> None:
    access = _admin(services)
    before = _records(services)
    for nothing in (Edits(), Edits(resets=("session_idle_hours", "log_level"))):
        assert _save(services, access, nothing, "") == 0
    assert _records(services) == before


def test_a_setting_not_changed_here_is_refused(services: Services) -> None:
    access = _admin(services)
    for name in ("oauth_microsoft_tenant", "no_such_setting"):
        with pytest.raises(BadRequestError, match="no setting changed here"):
            services.settings.review(access, Edits({name: "x"}))
