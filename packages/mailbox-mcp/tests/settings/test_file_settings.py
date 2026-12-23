"""The largest attachment handed over as the file itself: a number of
bytes for every program, which a setting lowers or raises, up to a most."""

from __future__ import annotations

import pydantic
import pytest

from benethos_mailbox_common.values import sizes
from benethos_mailbox_mcp.programs.oauth import OAuthSettings
from benethos_mailbox_mcp.programs.passthrough import PassthroughSettings
from benethos_mailbox_mcp.programs.token import TokenSettings
from benethos_mailbox_mcp.settings import FILE_BYTES, MAX_FILE_BYTES, Base, config

OAUTH = {
    "public_url": "https://mcp.example.org/mcp",
    "authorization_server": "https://auth.example.org",
}
PROGRAMS: list[tuple[type[Base], dict[str, str]]] = [
    (TokenSettings, {}),
    (PassthroughSettings, {}),
    (OAuthSettings, OAUTH),
]
NAME = "MAILBOX_MCP_AS_FILE_BYTES"


def test_the_largest_file_stays_below_what_a_reader_over_stdio_takes() -> None:
    """A client's reader of 32 MiB ended the connection on an answer
    above it. The file goes as base64, a third more, with the text of
    the answer around it. A setting may name more, for a client known
    to take it."""
    as_base64 = -(-FILE_BYTES // 3) * 4
    assert as_base64 + sizes.MIB < 32 * sizes.MIB
    assert FILE_BYTES < MAX_FILE_BYTES


@pytest.mark.parametrize(("kind", "given"), PROGRAMS)
def test_every_program_starts_at_the_largest(
    kind: type[Base], given: dict[str, str]
) -> None:
    assert config.load_settings(kind, None, **given).as_file_bytes == FILE_BYTES


@pytest.mark.parametrize(("kind", "given"), PROGRAMS)
def test_a_setting_names_another_up_to_the_most(
    kind: type[Base], given: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(NAME, "3000000")
    assert config.load_settings(kind, None, **given).as_file_bytes == 3_000_000
    monkeypatch.setenv(NAME, str(30 * sizes.MIB))
    assert config.load_settings(kind, None, **given).as_file_bytes == 30 * sizes.MIB
    for refused in ("0", str(MAX_FILE_BYTES + 1), "3 MiB"):
        monkeypatch.setenv(NAME, refused)
        with pytest.raises(pydantic.ValidationError):
            config.load_settings(kind, None, **given)
    monkeypatch.setenv(NAME, str(MAX_FILE_BYTES))
    assert config.load_settings(kind, None, **given).as_file_bytes == MAX_FILE_BYTES
