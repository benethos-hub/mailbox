"""The changes of the page in the domain: what it offers for each
setting changed here, and a setting it does not change refused."""

from __future__ import annotations

from typing import cast

import pytest

from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.data.storage import InMemorySettingsRepository
from benethos_mailbox_service.domain.activity import HOST, ActivityLog
from benethos_mailbox_service.domain.auth import AuthService
from benethos_mailbox_service.domain.rights import Access
from benethos_mailbox_service.domain.system import LiveSettings, Proof
from benethos_mailbox_service.domain.system import changes as module
from benethos_mailbox_service.domain.system.changes import Changes
from benethos_mailbox_service.domain.system.register import CHANGEABLE
from benethos_mailbox_service.domain.system.values import IN_STEP
from benethos_mailbox_service.errors import BadRequestError

ADMIN = Access("usr_a", "admin", [], service=["admin"])


def _changes() -> Changes:
    """The changes on a new installation whose settings the database
    holds. Nothing here reaches a confirmation."""
    live = LiveSettings(
        Settings(storage="memory"), InMemorySettingsRepository(), ActivityLog()
    )
    live.take_once()
    live.import_settings(HOST, overwrite=False)
    return Changes(live, cast(AuthService, object()))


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


async def test_a_setting_not_changed_here_is_refused() -> None:
    changes = _changes()
    with pytest.raises(BadRequestError, match="no setting changed here"):
        await changes.switch(ADMIN, "oauth_microsoft_tenant", True, Proof())
    with pytest.raises(BadRequestError, match="is a number"):
        await changes.switch(ADMIN, "rate_limit_per_minute", True, Proof())
    with pytest.raises(BadRequestError, match="is no number"):
        await changes.set_number(ADMIN, "connect_loopback", "1", Proof())
    with pytest.raises(BadRequestError, match="is a list"):
        await changes.switch(ADMIN, "connect_resources", True, Proof())
    with pytest.raises(BadRequestError, match="no list"):
        await changes.add(ADMIN, "connect_loopback", "x", Proof())
    with pytest.raises(BadRequestError, match="not chosen from values"):
        await changes.choose(ADMIN, "connect_loopback", "x", Proof())
    with pytest.raises(BadRequestError, match="is one of critical, error"):
        await changes.choose(ADMIN, "log_level", "loud", Proof())


async def test_a_setting_not_shown_is_not_offered_and_not_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(module, "NOT_SHOWN", frozenset({"connect_loopback"}))
    changes = _changes()
    assert "connect_loopback" not in changes.offered()
    with pytest.raises(BadRequestError, match="no setting changed here"):
        await changes.reset(ADMIN, "connect_loopback", Proof())
