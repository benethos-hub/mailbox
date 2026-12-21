"""Tools that change mail and folders: update_messages, create_folder and
update_folder."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest

from benethos_mailbox_mcp.errors import ApiError, ToolError
from benethos_mailbox_mcp.serving import server
from benethos_mailbox_mcp.tools import writing

BATCH = "/v1/accounts/acc_1/messages/batch"


# --- update_messages ------------------------------------------------------------------


async def test_marks_and_reports_each_id(api: Callable) -> None:
    handler = api(
        {
            "results": [
                {"id": "msg_1", "ok": True, "message": {"id": "msg_1"}},
                {
                    "id": "msg_2",
                    "ok": False,
                    "error": {"code": "not_found", "message": "no such message"},
                },
            ]
        }
    )
    result = await writing.update_messages(
        "acc_1", ["msg_1", "msg_2"], unread=False, starred=True
    )
    assert handler.posted() == [
        (
            BATCH,
            {
                "ids": ["msg_1", "msg_2"],
                "action": "update",
                "changes": {"unread": False, "starred": True},
            },
        )
    ]
    assert result == {
        "done": ["msg_1"],
        "failed": [{"id": "msg_2", "error": "no such message"}],
    }


async def test_move_by_role(api: Callable) -> None:
    """The API resolves roles: the server passes one on and asks for no
    folders."""
    handler = api({"results": [{"id": "msg_1", "ok": True}]})
    await writing.update_messages("acc_1", ["msg_1"], move_to="archive")
    assert [call.method for call in handler.calls] == ["POST"]
    assert handler.posted()[0][1]["changes"] == {"folder_ids": ["archive"]}


async def test_move_by_id_asks_for_no_folders(api: Callable) -> None:
    handler = api({"results": [{"id": "msg_1", "ok": True}]})
    await writing.update_messages("acc_1", ["msg_1"], move_to="fld_work")
    assert [call.method for call in handler.calls] == ["POST"]
    assert handler.posted()[0][1]["changes"] == {"folder_ids": ["fld_work"]}


async def test_a_role_the_account_lacks(make_client: Callable) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        error = {"code": "not_found", "message": "the account has no junk folder"}
        return httpx.Response(404, json={"error": error})

    make_client(refuse)
    with pytest.raises(ApiError, match="has no junk folder"):
        await writing.update_messages("acc_1", ["msg_1"], move_to="junk")


async def test_trash(api: Callable) -> None:
    handler = api({"results": [{"id": "msg_1", "ok": True}]})
    assert await writing.update_messages("acc_1", ["msg_1"], trash=True) == {
        "done": ["msg_1"],
        "failed": [],
    }
    assert handler.posted() == [(BATCH, {"ids": ["msg_1"], "action": "delete"})]


async def test_trash_goes_alone(api: Callable) -> None:
    api(None)
    with pytest.raises(ToolError, match="alone"):
        await writing.update_messages("acc_1", ["msg_1"], trash=True, unread=False)


async def test_nothing_to_change(api: Callable) -> None:
    api(None)
    with pytest.raises(ToolError, match="nothing to change"):
        await writing.update_messages("acc_1", ["msg_1"])


async def test_labels_and_keywords_added_and_taken_off(api: Callable) -> None:
    handler = api({"results": [{"id": "msg_1", "ok": True}]})
    await writing.update_messages(
        "acc_1",
        ["msg_1"],
        add_folders=["Label_1"],
        remove_folders=["inbox"],
        add_keywords=["urgent"],
        remove_keywords=["$junk"],
    )
    assert handler.posted()[0][1]["changes"] == {
        "add_folder_ids": ["Label_1"],
        "remove_folder_ids": ["inbox"],
        "add_keywords": ["urgent"],
        "remove_keywords": ["$junk"],
    }


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        ({"trash": True, "add_keywords": ["x"]}, "alone"),
        ({"move_to": "archive", "add_folders": ["Label_1"]}, "not beside"),
        ({"add_folders": [], "remove_keywords": []}, "nothing to change"),
    ],
)
async def test_label_changes_that_cannot_go(
    api: Callable, arguments: dict[str, Any], reason: str
) -> None:
    api(None)
    with pytest.raises(ToolError, match=reason):
        await writing.update_messages("acc_1", ["msg_1"], **arguments)


# --- create_folder --------------------------------------------------------------------


async def test_create_folder(api: Callable) -> None:
    handler = api({"id": "fld_new", "name": "Invoices", "role": None, "total": 0})
    assert await writing.create_folder("acc_1", "Invoices") == {
        "id": "fld_new",
        "name": "Invoices",
    }
    assert handler.posted() == [("/v1/accounts/acc_1/folders", {"name": "Invoices"})]


async def test_create_folder_below_a_role(api: Callable) -> None:
    handler = api({"id": "fld_new", "name": "2026"})
    await writing.create_folder("acc_1", "2026", parent="archive")
    assert handler.posted()[0][1] == {"name": "2026", "parent_id": "archive"}


# --- update_folder --------------------------------------------------------------------

FOLDER = "/v1/accounts/acc_1/folders/fld_1"


async def test_rename_a_folder(api: Callable) -> None:
    handler = api({"id": "fld_2", "name": "Bills"})
    assert await writing.update_folder("acc_1", "fld_1", name="Bills") == {
        "id": "fld_2",
        "name": "Bills",
    }
    [call] = handler.calls
    assert (call.method, call.path, call.body) == ("PATCH", FOLDER, {"name": "Bills"})


async def test_move_a_folder_into_another_or_to_the_top(api: Callable) -> None:
    handler = api({"id": "fld_1", "name": "2026"})
    await writing.update_folder("acc_1", "fld_1", parent="archive")
    await writing.update_folder("acc_1", "fld_1", to_top=True)
    assert [call.body for call in handler.calls] == [
        {"parent_id": "archive"},
        {"parent_id": None},
    ]


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [({}, "nothing to change"), ({"parent": "f", "to_top": True}, "not both")],
)
async def test_a_folder_change_that_cannot_go(
    api: Callable, arguments: dict[str, Any], reason: str
) -> None:
    api(None)
    with pytest.raises(ToolError, match=reason):
        await writing.update_folder("acc_1", "fld_1", **arguments)


# --- registration ---------------------------------------------------------------------


async def test_registered_by_the_right_and_marked() -> None:
    tools = {
        tool.name: tool
        for tool in await server.build_server(
            ["batch_messages", "create_folder"]
        ).list_tools()
    }
    assert set(tools) == {
        "list_accounts",
        "server_status",
        "update_messages",
        "create_folder",
    }
    update, create = tools["update_messages"], tools["create_folder"]
    assert update.annotations is not None and create.annotations is not None
    assert update.annotations.read_only_hint is False
    assert update.annotations.destructive_hint is True
    assert create.annotations.destructive_hint is False
