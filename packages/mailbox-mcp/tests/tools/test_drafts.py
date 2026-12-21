"""Draft tools: list, create, replace and delete drafts. Nothing is sent."""

from __future__ import annotations

import base64
import logging
from collections.abc import Callable
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError as SdkToolError

from benethos_mailbox_mcp import attach
from benethos_mailbox_mcp.attach import sources
from benethos_mailbox_mcp.errors import ToolError
from benethos_mailbox_mcp.rendering import mail as render
from benethos_mailbox_mcp.serving import server
from benethos_mailbox_mcp.tools import drafts
from benethos_mailbox_mcp.tools.compose import NewFile

DRAFTS = "/v1/accounts/acc_1/drafts"
SUMMARY = {
    "id": "msg_d",
    "date": "2026-09-24T10:00:00Z",
    "from": {"email": "me@example.com"},
    "to": [{"email": "bob@example.com", "name": "Bob"}],
    "subject": "Hello",
    "snippet": "not needed",
}


async def test_list_drafts(api: Callable) -> None:
    handler = api({"items": [SUMMARY], "next_cursor": None})
    assert await drafts.list_drafts("acc_1", limit=5) == {
        "drafts": [
            {
                "id": "msg_d",
                "date": "2026-09-24T10:00:00+00:00",
                "to": "Bob <bob@example.com>",
                "subject": "Hello",
            }
        ],
        "next_cursor": None,
        "note": render.DRAFTS_NOTE,
    }
    assert handler.calls == [("GET", DRAFTS, {"limit": "5"}, None)]


async def test_create_draft(api: Callable) -> None:
    handler = api(SUMMARY, status=201)
    result = await drafts.create_draft(
        "acc_1",
        to=["Bob <bob@example.com>"],
        bcc=["carol@example.com"],
        subject="Hello",
        text="Hi Bob",
    )
    assert result["id"] == "msg_d"
    [(method, path, _, body)] = handler.calls
    assert (method, path) == ("POST", DRAFTS)
    assert body == {
        "to": [{"email": "bob@example.com", "name": "Bob"}],
        "cc": [],
        "bcc": [{"email": "carol@example.com"}],
        "subject": "Hello",
        "text": "Hi Bob",
    }


async def test_a_reply_draft_names_its_original(api: Callable) -> None:
    handler = api(SUMMARY, status=201)
    await drafts.create_draft(
        "acc_1", text="Thanks", original_id="msg_1", action="reply_all"
    )
    body = handler.calls[0].body
    assert body["reference"] == {"message_id": "msg_1", "action": "reply_all"}
    assert body["to"] == []


async def test_not_an_address(api: Callable) -> None:
    handler = api(SUMMARY)
    with pytest.raises(ToolError, match="not an address: Bob"):
        await drafts.create_draft("acc_1", to=["Bob"])
    assert handler.calls == []


async def test_update_draft_replaces_it(api: Callable) -> None:
    handler = api(SUMMARY)
    await drafts.update_draft("acc_1", "msg_d", to=["bob@example.com"], text="v2")
    [(method, path, _, body)] = handler.calls
    assert (method, path) == ("PUT", f"{DRAFTS}/msg_d")
    assert body["text"] == "v2" and body["subject"] == ""
    assert "keep_attachments" not in body
    await drafts.update_draft("acc_1", "msg_d", text="v3", keep_attachments=["att_0"])
    assert handler.calls[-1].body["keep_attachments"] == ["att_0"]


async def test_delete_draft(api: Callable) -> None:
    handler = api(None)
    assert await drafts.delete_draft("acc_1", "msg_d") == "draft msg_d deleted"
    assert handler.calls == [("DELETE", f"{DRAFTS}/msg_d", {}, None)]


async def test_registered_by_the_right_and_marked() -> None:
    rights = ["list_drafts", "create_draft", "update_draft", "delete_draft"]
    tools = {t.name: t for t in await server.build_server(rights).list_tools()}
    assert set(tools) == {"list_accounts", "server_status", *rights}
    hints = {
        name: (t.annotations.read_only_hint, t.annotations.destructive_hint)  # type: ignore[union-attr]
        for name, t in tools.items()
    }
    assert hints["list_drafts"] == (True, None)
    assert hints["create_draft"] == (False, False)
    assert hints["update_draft"] == (False, True)
    assert hints["delete_draft"] == (False, True)


async def test_only_create_draft_with_that_right() -> None:
    names = {t.name for t in await server.build_server(["create_draft"]).list_tools()}
    assert names == {"list_accounts", "server_status", "create_draft"}


async def test_a_draft_in_html(api: Callable) -> None:
    handler = api(SUMMARY, status=201)
    await drafts.create_draft("acc_1", html="<p>Hi</p>", text="Hi")
    body = handler.calls[0].body
    assert (body["html"], body["text"]) == ("<p>Hi</p>", "Hi")


async def test_a_file_from_the_folder_through_the_server(
    api: Callable, tmp_path: Path
) -> None:
    """The server lets its tools read from the folder it was given."""
    handler = api(SUMMARY, status=201)
    (tmp_path / "report.pdf").write_bytes(b"%PDF-1.7")
    built = server.build_server(
        ["create_draft"], allowed=sources.Allowed(folders=(tmp_path.resolve(),))
    )
    arguments = {"filename": "report.pdf", "source": "report.pdf"}
    await built.call_tool(
        "create_draft", {"account_id": "acc_1", "attachments": [arguments]}
    )
    [attached] = handler.calls[0].body["attachments"]
    assert base64.b64decode(attached["data"]) == b"%PDF-1.7"
    assert attached["filename"] == "report.pdf"


async def test_without_a_folder_the_server_reads_no_path(
    api: Callable, tmp_path: Path
) -> None:
    handler = api(SUMMARY, status=201)
    (tmp_path / "report.pdf").write_bytes(b"%PDF-1.7")
    arguments = {"filename": "report.pdf", "source": str(tmp_path / "report.pdf")}
    built = server.build_server(["create_draft"])
    with pytest.raises(SdkToolError, match="MAILBOX_MCP_ATTACH_DIRS is not set"):
        await built.call_tool(
            "create_draft", {"account_id": "acc_1", "attachments": [arguments]}
        )
    assert handler.calls == []


async def test_a_refused_path_names_the_folder_to_the_model_alone(
    api: Callable, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The model reads the folder, to look again or to ask for another.
    The log names neither the folder nor the name."""
    handler = api(SUMMARY, status=201)
    folder = tmp_path.resolve()
    built = server.build_server(["create_draft"], allowed=sources.Allowed((folder,)))
    arguments = {"filename": "secret-name.pdf", "source": "missing.pdf"}
    with (
        caplog.at_level(logging.DEBUG, "benethos_mailbox_mcp"),
        pytest.raises(SdkToolError, match="no file of that name") as caught,
    ):
        await built.call_tool(
            "create_draft", {"account_id": "acc_1", "attachments": [arguments]}
        )
    assert str(folder) in str(caught.value)
    assert caplog.records
    for record in caplog.records:
        line = record.getMessage()
        assert str(folder) not in line and "secret-name" not in line
        assert "missing" not in line
    assert handler.calls == []


@pytest.mark.parametrize(
    "given", [{}, {"data": "QkVHSU4=", "source": "invitation.ics"}]
)
async def test_data_or_source_exactly_one(api: Callable, given: dict) -> None:
    handler = api(SUMMARY, status=201)
    with pytest.raises(ToolError, match="a.ics: give its data or its source"):
        await drafts.create_draft(
            "acc_1", attachments=[NewFile(filename="a.ics", **given)]
        )
    assert handler.calls == []


async def test_one_file_refused_of_two_calls_nothing(
    api: Callable, tmp_path: Path
) -> None:
    handler = api(SUMMARY, status=201)
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.7")
    with sources.allowing(sources.Allowed(folders=(tmp_path.resolve(),))):
        with pytest.raises(ToolError, match="b.pdf: there is no file"):
            await drafts.update_draft(
                "acc_1",
                "msg_d",
                attachments=[
                    NewFile(filename="a.pdf", source="a.pdf"),
                    NewFile(filename="b.pdf", source="b.pdf"),
                ],
            )
    assert handler.calls == []


async def test_the_size_counts_the_data_before_a_source(
    api: Callable, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the files before it took is no longer left for a file read."""
    monkeypatch.setattr(attach, "MAX_BYTES", 10)
    handler = api(SUMMARY, status=201)
    (tmp_path / "b.pdf").write_bytes(b"12345")
    data = base64.b64encode(b"123456").decode()
    with sources.allowing(sources.Allowed(folders=(tmp_path.resolve(),))):
        with pytest.raises(ToolError, match="b.pdf: 5 bytes is more than the 4"):
            await drafts.create_draft(
                "acc_1",
                attachments=[
                    NewFile(filename="a.txt", data=data),
                    NewFile(filename="b.pdf", source="b.pdf"),
                ],
            )
    assert handler.calls == []
