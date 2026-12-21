"""The refusals of a file to attach for a caller of the programs per
caller: none names a setting of this server, and none the path or the
URL given. Those of the token program stay as they are, in
test_sources.py."""

from __future__ import annotations

import httpx
import pytest

from benethos_mailbox_common.values import urls
from benethos_mailbox_mcp.attach import sources
from benethos_mailbox_mcp.errors import ToolError

SHARED = "https://files.example.org/shared/"
NOTHING = "Nothing was saved or sent."


def _never(request: httpx.Request) -> httpx.Response:
    raise AssertionError("nothing is requested")


async def _refused(source: str, *addresses: str) -> str:
    allowed = sources.Allowed(
        addresses=tuple(urls.fetch_address(each) for each in addresses),
        transport=httpx.MockTransport(_never),
        caller="caller-1",
    )
    with sources.allowing(allowed), pytest.raises(ToolError) as caught:
        await sources.read(source, "report.pdf", 100)
    said = str(caught.value)
    assert "MAILBOX_" not in said
    assert "hidden" not in said
    return said


async def test_without_an_address_an_administrator_adds_one() -> None:
    said = await _refused("https://files.example.org/hidden/report.pdf")
    assert said == (
        "report.pdf: no address to fetch a file from is allowed for you. An "
        "administrator of the mail service adds one. Give its content as data "
        f"instead. {NOTHING}"
    )


async def test_a_url_outside_names_the_callers_addresses() -> None:
    said = await _refused("https://other.example.org/hidden/report.pdf", SHARED)
    assert said == (
        "report.pdf: the URL lies under none of the addresses allowed for you: "
        "https://files.example.org:443/shared/. An administrator of the mail "
        f"service adds another one. Nothing was requested. {NOTHING}"
    )


@pytest.mark.parametrize("path", ["hidden/report.pdf", "/srv/hidden/report.pdf"])
async def test_a_path_is_read_from_no_disk(path: str) -> None:
    said = await _refused(path, SHARED)
    assert said == (
        "report.pdf: this server reads no file from its disk. Give a URL or "
        f"its content as data instead. {NOTHING}"
    )
