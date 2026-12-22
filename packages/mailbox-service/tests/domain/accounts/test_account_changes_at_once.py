"""Two changes of one account at once: each reads the account, logs in
and writes. The slower one must not write back what it read before."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.domain.accounts import Rename

from ...conftest import ADMIN


async def test_no_change_of_an_account_is_lost(
    services: Services, account_id: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    checks = services.accounts._checks
    real = checks.login

    async def slow(*args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(0.02)
        return await real(*args, **kwargs)

    monkeypatch.setattr(checks, "login", slow)
    change = services.accounts.update
    await asyncio.gather(
        change(ADMIN, account_id, settings={"x": "1"}),
        change(ADMIN, account_id, settings={"y": "2"}),
        change(ADMIN, account_id, rename=Rename("New name")),
    )
    settings = services.repositories.accounts.settings(account_id)
    assert (settings["x"], settings["y"]) == ("1", "2")
    assert services.accounts.get(ADMIN, account_id).display_name == "New name"
