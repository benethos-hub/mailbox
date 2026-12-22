"""A server whose callers each bring their own token fetches a file to
attach below the addresses the service names for that caller, and from
no folder: each caller its own list, asked again with its rights."""

from __future__ import annotations

import logging
from typing import Any

import httpx
import pytest

from benethos_mailbox_mcp.callers import Caller, Callers
from benethos_mailbox_mcp.serving.instance import Instance

from ..callers_helpers import ALICE, BOB, Service, app_of, connected
from ..clocks import Seconds
from ..rights_helpers import me_with
from .http_helpers import serving

SHARED = "https://files.example.org/shared/"
FILE = f"{SHARED}report.pdf"
DRAFTS = "/v1/accounts/acc_1/drafts"
SUMMARY = {
    "id": "msg_d",
    "date": "2026-09-24T10:00:00Z",
    "from": {"email": "me@example.com"},
    "subject": "Hello",
}


class Files:
    """The host of the files: every request kept, a PDF answered."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(str(request.url))
        return httpx.Response(200, content=b"%PDF-1.7")

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def _me(user: str, *urls: str) -> tuple[int, dict[str, Any]]:
    return 200, {**me_with("create_draft"), "user_id": user, "attach_urls": [*urls]}


@pytest.fixture
def service() -> Service:
    """Alice may fetch below ``SHARED``, Bob from nowhere. Both write drafts."""
    found = Service()
    found.answers[ALICE] = _me("usr_alice", SHARED)
    found.answers[BOB] = _me("usr_bob")
    found.routes[DRAFTS] = SUMMARY
    return found


def _draft(source: str) -> dict[str, Any]:
    return {
        "account_id": "acc_1",
        "subject": "Hello",
        "attachments": [{"filename": "report.pdf", "source": source}],
    }


def _said(result: Any) -> str:
    return "".join(getattr(part, "text", "") for part in result.content)


async def test_a_caller_fetches_below_its_own_addresses(service: Service) -> None:
    files = Files()
    with serving(app_of(service, fetching=files.transport())) as url:
        async with connected(url, ALICE) as alice:
            made = await alice.call_tool("create_draft", _draft(FILE))
            assert not made.is_error, _said(made)
            outside = await alice.call_tool(
                "create_draft", _draft("https://other.example.org/shared/report.pdf")
            )
            assert outside.is_error
    assert files.asked == [FILE]
    assert service.calls.count((ALICE, DRAFTS)) == 1


async def test_two_callers_do_not_share_their_addresses(service: Service) -> None:
    files = Files()
    with serving(app_of(service, fetching=files.transport())) as url:
        async with connected(url, ALICE) as alice, connected(url, BOB) as bob:
            refused = await bob.call_tool("create_draft", _draft(FILE))
            assert refused.is_error
            assert not (await alice.call_tool("create_draft", _draft(FILE))).is_error
    assert files.asked == [FILE]
    assert (BOB, DRAFTS) not in service.calls
    assert _said(refused) == (
        "Error executing tool create_draft: "
        "report.pdf: no address to fetch a file from is allowed for you. An "
        "administrator of the mail service adds one. Give its content as data "
        "instead. Nothing was saved or sent."
    )


def test_the_cap_of_one_caller_counts_its_user_not_its_token() -> None:
    """A second token of a user, or one an app renewed, is no second
    share of the fetches."""
    held = Instance(callers=Callers(Service().connect, lambda _: (), 60))
    first, second = Caller(user_id="usr_alice"), Caller(user_id="usr_alice")
    other, nobody = Caller(user_id="usr_bob"), Caller()
    counted = [held.allowed_for(each).caller for each in (first, second, other)]
    assert counted == ["usr_alice", "usr_alice", "usr_bob"]
    assert held.allowed_for(nobody).caller == nobody.id


async def test_no_path_is_read_for_a_caller(service: Service, tmp_path: Any) -> None:
    (tmp_path / "report.pdf").write_bytes(b"%PDF-1.7")
    with serving(app_of(service, fetching=Files().transport())) as url:
        async with connected(url, ALICE) as alice:
            refused = await alice.call_tool(
                "create_draft", _draft(str(tmp_path / "report.pdf"))
            )
    assert refused.is_error
    assert (ALICE, DRAFTS) not in service.calls


async def test_a_change_at_the_service_reaches_the_caller_with_its_rights(
    service: Service,
) -> None:
    files = Files()
    clock = Seconds()
    service.answers[ALICE] = _me("usr_alice")
    app = app_of(service, clock=clock, fetching=files.transport())
    with serving(app) as url:
        async with connected(url, ALICE) as alice:
            assert (await alice.call_tool("create_draft", _draft(FILE))).is_error
            service.answers[ALICE] = _me("usr_alice", SHARED)
            # Not before the rights are asked again.
            assert (await alice.call_tool("create_draft", _draft(FILE))).is_error
            clock.now += 60
            made = await alice.call_tool("create_draft", _draft(FILE))
            assert not made.is_error, _said(made)
    assert files.asked == [FILE]


async def test_an_address_this_server_does_not_take_is_left_out_unnamed(
    service: Service, caplog: pytest.LogCaptureFixture
) -> None:
    files = Files()
    service.answers[ALICE] = _me("usr_alice", "ftp://hidden.example.org/files/", SHARED)
    with (
        caplog.at_level(logging.INFO),
        serving(app_of(service, fetching=files.transport())) as url,
    ):
        async with connected(url, ALICE) as alice:
            made = await alice.call_tool("create_draft", _draft(FILE))
            assert not made.is_error, _said(made)
    left = [r.getMessage() for r in caplog.records if "left out" in r.getMessage()]
    assert left == [
        "left out 1 of the addresses to fetch a file from for user usr_alice: "
        "they break a rule this server compares a URL by"
    ]
    assert not any("hidden" in r.getMessage() for r in caplog.records)


async def test_a_caller_reads_of_a_url_alone(service: Service) -> None:
    with serving(app_of(service)) as url:
        async with connected(url, ALICE) as alice:
            listed = (await alice.list_tools()).tools
    [draft] = [tool for tool in listed if tool.name == "create_draft"]
    said = " ".join((draft.description or "").split())
    assert "attachments attaches new files, by content or URL, attach_from" in said
    source = draft.input_schema["$defs"]["NewFile"]["properties"]["source"]
    assert source["description"].startswith("An https URL another service")
    assert all(len(tool.description or "") < 700 for tool in listed)
