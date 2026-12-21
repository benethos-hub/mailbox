"""The settings of the page saved at once: every change of one save
written in one step after one proof, a record for each, nothing written
while a value is refused or the proof is wrong, and a field nobody
touched never written."""

from __future__ import annotations

import asyncio
import json

import pytest

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.domain.activity import Actor
from benethos_mailbox_service.domain.auth import Proof
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.domain.system import Typed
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


def _was(services: Services, name: str) -> str:
    """The field of ``name`` as the page makes it."""
    value = getattr(services.settings.live.current(), name)
    if isinstance(value, bool):
        return "1" if value else ""
    if isinstance(value, list):
        return json.dumps(value)
    return str(value)


def _typed(services: Services, name: str, *values: str, reset: bool = False) -> Typed:
    return Typed(tuple(values), _was(services, name), reset)


def _flip(services: Services, name: str) -> Typed:
    """The tick of ``name`` turned the other way."""
    on = bool(getattr(services.settings.live.current(), name))
    return _typed(services, name, *(() if on else ("1",)))


def _save(
    services: Services, access: Access, typed: dict[str, Typed], password: str
) -> int:
    return asyncio.run(services.settings.save(access, typed, Proof(password)))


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
        {"rate_limit_per_minute": _typed(services, "rate_limit_per_minute", "0")},
        UI_PASSWORD,
    )
    typed = {
        "connect_loopback": _flip(services, "connect_loopback"),
        "session_idle_hours": _typed(services, "session_idle_hours", "0.5"),
        "connect_redirect_hosts": _typed(services, "connect_redirect_hosts", *hosts),
        "rate_limit_per_minute": _typed(services, "rate_limit_per_minute", reset=True),
        # As the page showed it: no change.
        "log_level": _typed(services, "log_level", live.current().log_level),
    }
    before = len(_changed(services))
    assert _save(services, access, typed, UI_PASSWORD) == 4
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
    typed = {
        "connect_loopback": _flip(services, "connect_loopback"),
        "session_idle_hours": _typed(services, "session_idle_hours", ""),
        "log_level": _typed(services, "log_level", "loud"),
    }
    review = services.settings.review(access, typed)
    assert review.refused == {
        "session_idle_hours": "a number is not empty",
        "log_level": "one of critical, error, warning, info, debug, trace",
    }
    with pytest.raises(BadRequestError, match="a number is not empty"):
        _save(services, access, typed, UI_PASSWORD)
    assert live.current().connect_loopback is loopback
    assert len(_changed(services)) == before


def test_a_number_outside_its_bounds_is_refused_at_its_field(
    services: Services,
) -> None:
    access = _admin(services)
    typed = {
        "sessions_per_user": _typed(services, "sessions_per_user", "0"),
        "sign_in_failures": _typed(services, "sign_in_failures", "2.5"),
        "session_idle_hours": _typed(services, "session_idle_hours", "-1"),
    }
    review = services.settings.review(access, typed)
    assert review.refused == {
        "sessions_per_user": "a whole number, at least 1",
        "sign_in_failures": "a whole number, at least 1",
        "session_idle_hours": "a number above 0",
    }
    assert review.whole is None
    # A whole number typed with ".0" is taken as that number.
    whole = {"sessions_per_user": _typed(services, "sessions_per_user", "3.0")}
    assert services.settings.review(access, whole).values == {"sessions_per_user": "3"}


def test_a_wrong_proof_writes_nothing_and_counts(services: Services) -> None:
    access = _admin(services)
    live = services.settings.live
    loopback = live.current().connect_loopback
    typed = {
        "connect_loopback": _flip(services, "connect_loopback"),
        "session_idle_hours": _typed(services, "session_idle_hours", "2"),
    }
    for password in ("", "wrong"):
        with pytest.raises(BadRequestError, match="the password is not right"):
            _save(services, access, typed, password)
    assert live.current().connect_loopback is loopback
    assert live.current().session_idle_hours == 8
    # One wrong password counted per save, not one per change.
    assert sum("typed a wrong password" in r for r in _records(services)) == 2


def test_two_values_that_hold_together_are_checked_as_a_whole(
    services: Services,
) -> None:
    access = _admin(services)
    live = services.settings.live
    alone = {"webhook_longest_retry": _typed(services, "webhook_longest_retry", "10")}
    review = services.settings.review(access, alone)
    assert review.whole is not None
    assert "must not be shorter than webhook_first_retry" in review.whole
    together = {
        **alone,
        "webhook_first_retry": _typed(services, "webhook_first_retry", "5"),
    }
    assert _save(services, access, together, UI_PASSWORD) == 2
    assert live.current().webhook_longest_retry == 10


def test_an_entry_typed_twice_is_refused(services: Services) -> None:
    access = _admin(services)
    twice = Typed((HOST, HOST), _was(services, "connect_redirect_hosts"))
    review = services.settings.review(access, {"connect_redirect_hosts": twice})
    assert review.refused == {"connect_redirect_hosts": f"{HOST} stands twice"}


def test_a_save_without_a_change_asks_nothing(services: Services) -> None:
    access = _admin(services)
    before = _records(services)
    typed = {
        name: _typed(services, name, _was(services, name))
        for name in ("session_idle_hours", "log_level")
    }
    typed["connect_loopback"] = _typed(
        services,
        "connect_loopback",
        *(("1",) if _was(services, "connect_loopback") else ()),
    )
    assert _save(services, access, typed, "") == 0
    assert _records(services) == before


def test_a_field_nobody_touched_never_writes(services: Services) -> None:
    access = _admin(services)
    live = services.settings.live
    shown = _typed(services, "session_idle_hours", _was(services, "session_idle_hours"))
    # Another administrator saves in between.
    live.set("session_idle_hours", 2, Actor.of(access))
    loopback = {"connect_loopback": _flip(services, "connect_loopback")}
    assert (
        _save(services, access, {"session_idle_hours": shown, **loopback}, UI_PASSWORD)
        == 1
    )
    assert live.current().session_idle_hours == 2


def test_a_setting_not_changed_here_is_refused(services: Services) -> None:
    access = _admin(services)
    for name in ("oauth_microsoft_tenant", "no_such_setting"):
        with pytest.raises(BadRequestError, match="no setting changed here"):
            services.settings.review(access, {name: Typed(("x",), "")})
