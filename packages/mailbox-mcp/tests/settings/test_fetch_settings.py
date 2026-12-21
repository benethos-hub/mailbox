"""How many files a program fetches to attach at once: a number for
every program, and one per caller in the programs per caller."""

from __future__ import annotations

import pydantic
import pytest

from benethos_mailbox_mcp.programs.oauth import OAuthSettings
from benethos_mailbox_mcp.programs.passthrough import PassthroughSettings
from benethos_mailbox_mcp.programs.token import TokenSettings
from benethos_mailbox_mcp.settings import config

OAUTH = {
    "public_url": "https://mcp.example.org/mcp",
    "authorization_server": "https://auth.example.org",
}


def test_the_numbers_start_at_eight_and_two() -> None:
    assert config.load_settings(TokenSettings, None).attach_fetches_at_once == 8
    assert "attach_fetches_per_caller" not in TokenSettings.model_fields
    for kind, given in ((PassthroughSettings, {}), (OAuthSettings, OAUTH)):
        found = config.load_settings(kind, None, **given)
        assert (found.attach_fetches_at_once, found.attach_fetches_per_caller) == (
            8,
            2,
        )


NUMBERS = [
    "MAILBOX_MCP_ATTACH_FETCHES_AT_ONCE",
    "MAILBOX_MCP_ATTACH_FETCHES_PER_CALLER",
]


@pytest.mark.parametrize("name", NUMBERS)
def test_none_at_once_is_refused(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name, "0")
    with pytest.raises(pydantic.ValidationError):
        config.load_settings(PassthroughSettings, None)
    monkeypatch.setenv(name, "3")
    found = config.load_settings(PassthroughSettings, None)
    assert 3 in (found.attach_fetches_at_once, found.attach_fetches_per_caller)
