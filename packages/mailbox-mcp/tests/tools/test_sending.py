"""Send tools: send_message and send_draft, each call with its own
idempotency key."""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Callable
from pathlib import Path

import pytest

from benethos_mailbox_mcp.attach import sources
from benethos_mailbox_mcp.errors import ToolError
from benethos_mailbox_mcp.serving import server
from benethos_mailbox_mcp.tools import compose, sending
from benethos_mailbox_mcp.tools.compose import FromMessage, NewFile

SENT = {"message_id_header": "<m1@example.com>", "sent_copy_id": "msg_s", "refused": []}
SEND_DRAFT = "/v1/accounts/acc_1/drafts/msg_d/send"


async def test_send_message(api: Callable) -> None:
    handler = api(SENT)
    result = await sending.send_message(
        "acc_1", to=["bob@example.com"], subject="Hi", text="Hello"
    )
    assert result == {
        "sent": True,
        "message_id_header": "<m1@example.com>",
        "sent_copy_id": "msg_s",
    }
    [call], [key] = handler.calls, handler.keys
    assert call.path == "/v1/accounts/acc_1/send"
    assert key is not None and key.startswith("mcp-") and len(key) == 4 + 64
    assert call.body == {
        "to": [{"email": "bob@example.com"}],
        "cc": [],
        "bcc": [],
        "subject": "Hi",
        "text": "Hello",
    }


async def test_the_same_call_gives_the_same_key(api: Callable) -> None:
    handler = api(SENT)
    for text in ("Hello", "Hello", "Hello again"):
        await sending.send_message("acc_1", to=["bob@example.com"], text=text)
    await sending.send_message("acc_2", to=["bob@example.com"], text="Hello")
    keys = handler.keys
    assert keys[0] == keys[1]
    assert len(set(keys)) == 3


async def test_a_reply_by_reference(api: Callable) -> None:
    handler = api({**SENT, "original_marked": False})
    result = await sending.send_message("acc_1", text="Thanks", original_id="msg_1")
    body = handler.calls[0].body
    assert body["reference"] == {"message_id": "msg_1", "action": "reply"}
    # The account writes no $answered: the model learns so.
    assert result["original_marked"] is False


async def test_a_reply_without_the_quote_and_a_forward_as_a_file(
    api: Callable,
) -> None:
    handler = api(SENT)
    await sending.send_message("acc_1", text="Yes.", original_id="msg_1", quote=False)
    await sending.send_message(
        "acc_1",
        to=["bob@example.com"],
        original_id="msg_1",
        action="forward",
        forward_as="attachment",
    )
    assert [call.body["reference"] for call in handler.calls] == [
        {"message_id": "msg_1", "action": "reply", "quote": False},
        {"message_id": "msg_1", "action": "forward", "forward_as": "attachment"},
    ]


async def test_attachments_and_a_reply_to(api: Callable) -> None:
    handler = api(SENT)
    await sending.send_message(
        "acc_1",
        to=["bob@example.com"],
        reply_to=["Office <office@example.com>"],
        attachments=[
            NewFile(filename="a.ics", content_type="text/calendar", data="QkVHSU4=")
        ],
        attach_from=[FromMessage(message_id="msg_2", attachment_id="att_0")],
    )
    body = handler.calls[0].body
    assert body["reply_to"] == [{"email": "office@example.com", "name": "Office"}]
    assert body["attachments"] == [
        {"filename": "a.ics", "content_type": "text/calendar", "data": "QkVHSU4="}
    ]
    assert body["attachments_from"] == [
        {"message_id": "msg_2", "attachment_id": "att_0"}
    ]


async def test_data_that_is_the_text_itself_is_named(api: Callable) -> None:
    api(SENT)
    with pytest.raises(ToolError, match="not base64: the data of a.txt"):
        await compose.files([compose.NewFile(filename="a.txt", data="größe")])


async def test_an_attachment_that_is_not_base64(api: Callable) -> None:
    api(SENT)
    with pytest.raises(ToolError, match="not base64: the data of a.txt"):
        await sending.send_message(
            "acc_1",
            to=["bob@example.com"],
            attachments=[NewFile(filename="a.txt", data="no base64!")],
        )


async def test_refused_recipients_are_named(api: Callable) -> None:
    api({**SENT, "refused": ["gone@example.com"]})
    result = await sending.send_message("acc_1", to=["gone@example.com", "b@x.example"])
    assert result["refused"] == ["gone@example.com"]


async def test_send_draft(api: Callable) -> None:
    handler = api(SENT)
    assert (await sending.send_draft("acc_1", "msg_d"))["sent"] is True
    await sending.send_draft("acc_1", "msg_d")
    await sending.send_draft("acc_1", "msg_e")
    assert [c.path for c in handler.calls[:2]] == [SEND_DRAFT, SEND_DRAFT]
    assert handler.calls[0].body is None
    first, again, other = handler.keys
    assert first == again and first != other


async def test_registered_only_with_the_send_rights() -> None:
    assert {
        t.name for t in await server.build_server(["create_draft"]).list_tools()
    } == {"list_accounts", "server_status", "create_draft"}
    tools = {
        t.name: t
        for t in await server.build_server(["send_message", "send_draft"]).list_tools()
    }
    assert set(tools) == {
        "list_accounts",
        "server_status",
        "send_message",
        "send_draft",
    }
    for name in ("send_message", "send_draft"):
        annotations = tools[name].annotations
        assert annotations is not None and annotations.destructive_hint is True


async def test_send_html(api: Callable) -> None:
    handler = api(SENT)
    await sending.send_message(
        "acc_1", to=["bob@example.com"], html='<p style="color:red">Hi</p>'
    )
    body = handler.calls[0].body
    assert body["html"] == '<p style="color:red">Hi</p>'
    assert body["text"] == ""  # the service makes the text part


async def test_the_html_field_is_offered() -> None:
    tools = {
        t.name: t
        for t in await server.build_server(
            ["send_message", "create_draft", "update_draft"]
        ).list_tools()
    }
    for name in ("send_message", "create_draft", "update_draft"):
        html = tools[name].input_schema["properties"]["html"]
        assert "Inline styles" in html["description"], name


def test_the_key_is_written_as_the_service_writes_a_fingerprint() -> None:
    """Keys sorted, no spaces, ASCII: the same text for the same call,
    whatever the order of its arguments."""
    text = '["send_message","acc_1",{"a":[1],"b":"Gr\\u00fc\\u00dfe"}]'
    expected = "mcp-" + hashlib.sha256(text.encode()).hexdigest()
    for arguments in ({"b": "Grüße", "a": [1]}, {"a": [1], "b": "Grüße"}):
        key = sending._idempotency_key("send_message", "acc_1", arguments)
        assert key == expected


async def test_a_file_from_the_folder_is_sent(api: Callable, tmp_path: Path) -> None:
    handler = api(SENT)
    (tmp_path / "plan.csv").write_bytes(b"a,b;")
    with sources.allowing(sources.Allowed(folders=(tmp_path.resolve(),))):
        await sending.send_message(
            "acc_1",
            to=["bob@example.com"],
            attachments=[NewFile(filename="plan.csv", source="plan.csv")],
        )
    [attached] = handler.calls[0].body["attachments"]
    assert base64.b64decode(attached["data"]) == b"a,b;"


async def test_a_send_with_data_and_source_sends_nothing(api: Callable) -> None:
    handler = api(SENT)
    both = NewFile(filename="a.ics", data="QkVHSU4=", source="a.ics")
    with pytest.raises(ToolError, match="exactly one of them"):
        await sending.send_message("acc_1", to=["bob@example.com"], attachments=[both])
    assert handler.calls == []


@pytest.mark.parametrize(
    ("filename", "given", "sent"),
    [
        ("report.pdf", None, "application/pdf"),
        ("REPORT.PDF", None, "application/pdf"),
        ("notes", None, "application/octet-stream"),
        ("report.pdf", "text/plain", "text/plain"),
    ],
)
async def test_the_type_follows_from_the_name_unless_given(
    api: Callable, filename: str, given: str | None, sent: str
) -> None:
    handler = api(SENT)
    attached = NewFile(filename=filename, content_type=given, data="QkVHSU4=")
    await sending.send_message("acc_1", to=["bob@example.com"], attachments=[attached])
    assert handler.calls[0].body["attachments"][0]["content_type"] == sent
