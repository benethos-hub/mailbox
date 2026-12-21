"""The changes of the page in the domain: what it offers for each
setting changed here, a value held to the rule of its kind, and a
setting it does not change refused."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import pytest

from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import InMemorySettingsRepository
from benethos_mailbox_service.domain.activity import HOST, SERVICE, ActivityLog
from benethos_mailbox_service.domain.auth import AuthService
from benethos_mailbox_service.domain.system import LiveSettings, Review, Typed
from benethos_mailbox_service.domain.system import changes as module
from benethos_mailbox_service.domain.system.changes import Changes, Offered
from benethos_mailbox_service.domain.system.register import CHANGEABLE
from benethos_mailbox_service.domain.system.saving import Saving
from benethos_mailbox_service.domain.system.values import IN_STEP
from benethos_mailbox_service.errors import BadRequestError

MCP = "https://mcp.example.org/mcp"
ADDED = "https://mcp.example.org/other"


def _live(**settings: Any) -> LiveSettings:
    """A new installation whose settings the database holds."""
    live = LiveSettings(
        Settings(storage="memory", **settings),
        InMemorySettingsRepository(),
        ActivityLog(),
    )
    live.take_once()
    live.import_settings(HOST, overwrite=False)
    return live


def _changes() -> Changes:
    """The changes of the page. Nothing here reaches a confirmation."""
    return Changes(_live(), cast(AuthService, object()))


@dataclass
class _Saving:
    """The save of the page with what it needs at hand."""

    live: LiveSettings
    offered: Callable[[], dict[str, Offered]]
    review: Callable[[dict[str, Typed]], Review]


def _saving() -> _Saving:
    """The save of the page, the settings file naming one MCP server."""
    live = _live(connect_resources=[MCP])
    changes = Changes(live, cast(AuthService, object()))
    saving = Saving(live, cast(AuthService, object()), changes.offered)
    return _Saving(live, changes.offered, saving.review)


def test_each_setting_changed_here_is_offered_and_confirmed() -> None:
    offered = _changes().offered()
    # The apps of the providers change as a whole, not one by one.
    assert sorted(offered) == sorted(CHANGEABLE - IN_STEP)
    assert all(offer.confirm for offer in offered.values())
    assert offered["connect_redirect_hosts"].listed
    assert not offered["connect_redirect_hosts"].switch
    assert offered["connect_loopback"].switch
    assert not offered["connect_loopback"].number
    assert offered["session_idle_hours"].number
    assert not offered["session_idle_hours"].switch


def test_a_value_is_held_to_the_rule_of_its_kind() -> None:
    saving = _saving()
    with pytest.raises(BadRequestError, match="no setting changed here"):
        saving.review({"oauth_microsoft_tenant": Typed(("x",), "")})
    review = saving.review(
        {
            "rate_limit_per_minute": Typed(("soon",), "120"),
            "log_level": Typed(("loud",), "info"),
            "connect_resources": Typed((MCP,), "[]"),
        }
    )
    assert review.refused == {
        "rate_limit_per_minute": "soon is no number",
        "log_level": "one of critical, error, warning, info, debug, trace",
        "connect_resources": f"the settings file names {MCP} already",
    }


def test_an_entry_of_the_settings_file_stays_when_the_others_go() -> None:
    saving = _saving()
    added = Typed((ADDED,), "[]")
    review = saving.review({"connect_resources": added})
    [change] = review.changes
    assert change.after == [MCP, ADDED]
    # Every entry added taken away: the one of the file stays.
    saving.live.save({"connect_resources": [ADDED]}, (), SERVICE)
    review = saving.review({"connect_resources": Typed((), json.dumps([ADDED]))})
    [change] = review.changes
    assert change.after == [MCP]


def test_a_setting_not_shown_is_not_offered_and_not_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(module, "NOT_SHOWN", frozenset({"connect_loopback"}))
    saving = _saving()
    assert "connect_loopback" not in saving.offered()
    with pytest.raises(BadRequestError, match="no setting changed here"):
        saving.review({"connect_loopback": Typed((), "1", reset=True)})


@pytest.mark.parametrize("typed", ["inf", "Infinity", "-inf", "1e400", "nan"])
def test_a_number_that_is_not_finite_is_refused_at_its_setting(typed: str) -> None:
    saving = _saving()
    review = saving.review(
        {
            "webhook_timeout": Typed((typed,), "10"),
            "session_max_hours": Typed((typed,), "12"),
        }
    )
    assert review.refused == {
        "webhook_timeout": f"{typed} is no number",
        "session_max_hours": f"{typed} is no number",
    }
    assert review.changes == ()
