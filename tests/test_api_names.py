"""Names the MCP server takes from the API as literals, held to the API's
own document, docs/mailbox-service/openapi.json, and numbers its tools
name, held to the service's constants. The MCP server cannot import the
service, so they are checked here, where both are read."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import Any, get_args, get_type_hints

import pytest

from benethos_mailbox_common.values import sizes
from benethos_mailbox_mcp.attach import refusals
from benethos_mailbox_mcp.callers import store as store_module
from benethos_mailbox_mcp.rendering import answers
from benethos_mailbox_mcp.serving import rights
from benethos_mailbox_service.config import Settings
from benethos_mailbox_service.domain.auth import tokens
from benethos_mailbox_service.domain.mailbox import links
from benethos_mailbox_service.domain.mailbox.outgoing import checks, idempotency
from benethos_mailbox_service.domain.mailbox.outgoing.outbox import queueing

from .repository_helpers import ROOT

RENDER = ROOT / "packages/mailbox-mcp/src/benethos_mailbox_mcp/rendering/mail.py"


def _keys_of(path: Path, name: str) -> set[str]:
    """The keys of the dict a module assigns to ``name``."""
    tree = ast.parse(path.read_text("utf-8"))
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(getattr(t, "id", "") == name for t in node.targets)
            and isinstance(node.value, ast.Dict)
        ):
            return {ast.literal_eval(key) for key in node.value.keys if key}
    raise AssertionError(f"{path} assigns no dict {name}")


def test_the_limits_an_account_names_are_capabilities_of_the_api() -> None:
    """``render.ACCOUNT_LIMITS`` names what an account cannot do by the
    API's ``Capability``. A name the API does not know would never match."""
    document = json.loads(
        (ROOT / "docs/mailbox-service/openapi.json").read_text("utf-8")
    )
    capabilities = set(document["components"]["schemas"]["Capability"]["enum"])
    limits = _keys_of(RENDER, "ACCOUNT_LIMITS")
    assert limits, "ACCOUNT_LIMITS is empty"
    assert limits <= capabilities, sorted(limits - capabilities)


def _openapi() -> dict[str, Any]:
    return json.loads((ROOT / "docs/mailbox-service/openapi.json").read_text("utf-8"))


def test_the_states_of_the_outbox_are_the_apis() -> None:
    """``answers.OutboxJobState`` is what ``list_outbox`` filters by and
    what a job's state reads as: the API's states, no more, no fewer."""
    route = _openapi()["paths"]["/v1/accounts/{account_id}/outbox"]["get"]
    [state] = [p for p in route["parameters"] if p["name"] == "state"]
    [named] = [s for s in state["schema"]["anyOf"] if "enum" in s]
    assert set(get_args(answers.OutboxJobState)) == set(named["enum"])


def test_each_status_of_an_account_has_its_attention() -> None:
    """``render.ATTENTION`` says what to tell the user for each status
    the API names, and for none it does not."""
    status = _openapi()["components"]["schemas"]["AccountStatus"]["enum"]
    assert _keys_of(RENDER, "ATTENTION") == set(status)


def _tool(name: str) -> dict[str, Any]:
    """A tool as the token program lists it."""
    record = json.loads(
        (ROOT / "docs/mailbox-mcp/mcp-tools-token.json").read_text("utf-8")
    )
    tools = record["tools"] if isinstance(record, dict) else record
    [found] = [t for t in tools if t["name"] == name]
    return found


def _parameter(tool: str, name: str) -> str:
    """The description of a parameter of a tool, its white space made one."""
    schema = _tool(tool)["inputSchema"]["properties"][name]
    return " ".join(json.dumps(schema).split())


def _set(schema: dict[str, Any]) -> dict[str, Any]:
    """A schema where it holds a value, without the null beside it."""
    [found] = [s for s in schema.get("anyOf", [schema]) if s.get("type") != "null"]
    return found


def _argument(tool: str, name: str) -> dict[str, Any]:
    return _set(_tool(tool)["inputSchema"]["properties"][name])


def _field(schema: str, name: str) -> dict[str, Any]:
    return _set(_openapi()["components"]["schemas"][schema]["properties"][name])


def _query(path: str, name: str) -> dict[str, Any]:
    route = _openapi()["paths"][path]["get"]
    [found] = [p for p in route["parameters"] if p["name"] == name]
    return _set(found["schema"])


@pytest.mark.parametrize("path", ["/v1/messages", "/v1/accounts/{account_id}/messages"])
@pytest.mark.parametrize(
    ("argument", "filter_"),
    [("text", "q"), ("sender", "from"), ("to", "to"), ("subject", "subject")],
)
def test_a_filter_of_the_search_is_as_long_as_the_api_takes_it(
    path: str, argument: str, filter_: str
) -> None:
    """The API holds the characters and their number in one pattern, the
    tool the number beside it, so a model reads it."""
    found = _argument("search_messages", argument)
    assert found["pattern"].endswith("*$") and found["minLength"] == 1
    longest = found["maxLength"]
    as_one = found["pattern"].removesuffix("*$") + f"{{1,{longest}}}$"
    assert as_one == _query(path, filter_)["pattern"]
    assert f"at most {longest} characters" in _parameter("search_messages", argument)


@pytest.mark.parametrize("path", ["/v1/changes", "/v1/accounts/{account_id}/changes"])
def test_the_changes_of_one_answer_are_as_many_as_the_api_takes(path: str) -> None:
    ours, theirs = _argument("whats_new", "limit"), _query(path, "limit")
    assert (ours["minimum"], ours["maximum"]) == (theirs["minimum"], theirs["maximum"])


@pytest.mark.parametrize(
    ("tool", "argument", "schema", "name"),
    [
        ("update_messages", "message_ids", "MessageBatch", "ids"),
        ("update_messages", "add_folders", "MessageUpdate", "add_folder_ids"),
        ("update_messages", "remove_folders", "MessageUpdate", "remove_folder_ids"),
        ("update_messages", "add_keywords", "MessageUpdate", "add_keywords"),
        ("update_messages", "remove_keywords", "MessageUpdate", "remove_keywords"),
        ("send_message", "attach_from", "SendRequest", "attachments_from"),
        ("create_draft", "attach_from", "DraftMessage", "attachments_from"),
        ("update_draft", "attach_from", "DraftReplacement", "attachments_from"),
    ],
)
def test_a_list_takes_as_many_as_the_api(
    tool: str, argument: str, schema: str, name: str
) -> None:
    assert _argument(tool, argument)["maxItems"] == _field(schema, name)["maxItems"]


def test_a_mail_names_as_many_addresses_as_the_service_takes() -> None:
    for tool in ("send_message", "create_draft", "update_draft"):
        for argument in ("to", "cc", "bcc"):
            assert _argument(tool, argument)["maxItems"] == checks.MAX_RECIPIENTS


def test_the_name_of_a_file_is_as_long_as_the_api_takes_it() -> None:
    for tool in ("send_message", "create_draft", "update_draft"):
        file = _tool(tool)["inputSchema"]["$defs"]["NewFile"]["properties"]["filename"]
        theirs = _field("OutgoingAttachment", "filename")
        assert (file["minLength"], file["maxLength"]) == (
            theirs["minLength"],
            theirs["maxLength"],
        )


@pytest.mark.parametrize(
    ("tool", "schema"),
    [("create_folder", "FolderCreate"), ("update_folder", "FolderUpdate")],
)
def test_the_name_of_a_folder_is_as_long_as_the_api_takes_it(
    tool: str, schema: str
) -> None:
    """The API holds the length in its pattern."""
    longest = _argument(tool, "name")["maxLength"]
    pattern = re.compile(_field(schema, "name")["pattern"])
    assert pattern.search("x" * longest) and not pattern.search("x" * (longest + 1))


def test_the_roles_of_a_folder_are_the_apis() -> None:
    """``list_folders`` names them for the model, and so does its answer."""
    roles = _openapi()["components"]["schemas"]["FolderRole"]["enum"]
    described = " ".join(_tool("list_folders")["description"].split())
    assert f"role ({', '.join(roles)})" in described
    [said] = [
        each.description
        for each in get_type_hints(answers.Folder, include_extras=True)[
            "role"
        ].__metadata__
    ]
    assert said.startswith(f"{', '.join(roles[:-1])} or {roles[-1]}.")


def test_the_attachments_name_the_size_the_service_takes() -> None:
    """The parameter names it, and a file read by its source is held
    to it before the service is asked."""
    assert refusals.MAX_BYTES == checks.MAX_ATTACHMENT_BYTES
    mib = checks.MAX_ATTACHMENT_BYTES // sizes.MIB
    for tool in ("send_message", "create_draft", "update_draft"):
        assert f"{mib} MiB together at most" in _parameter(tool, "attachments"), tool


def test_a_send_at_names_how_far_ahead_the_service_takes_it() -> None:
    days = queueing.FURTHEST.days
    for tool in ("send_message", "send_draft"):
        assert f"at most {days} days ahead" in _parameter(tool, "send_at"), tool


def test_the_sending_tools_name_the_window_of_a_repeated_send() -> None:
    """``send_message`` and ``send_draft`` say how long the same call
    sends nothing, the time the service keeps an idempotency key."""
    record = json.loads(
        (ROOT / "docs/mailbox-mcp/mcp-tools-token.json").read_text("utf-8")
    )
    tools = record["tools"] if isinstance(record, dict) else record
    described = {t["name"]: " ".join(t["description"].split()) for t in tools}
    hours = int(idempotency.KEEP.total_seconds() // 3600)
    for name in ("send_message", "send_draft"):
        assert f"within {hours} hours" in described[name], name


def test_a_link_names_the_lifetime_the_service_gives_it() -> None:
    """``share_attachment`` tells the model to leave ``expires_in`` out
    and names the service's lifetime, which is also the most."""
    text = _parameter("share_attachment", "expires_in")
    assert f"{links.LINK_SECONDS} seconds unless set otherwise" in text
    assert "Leave it out otherwise" in text


def test_the_door_holds_the_services_token_shape_and_lockout() -> None:
    """The MCP server tells an API token by its prefix, answers a refused
    one for the service's lockout window, and says how many failures
    lock an address out."""
    assert store_module.API_TOKEN_PREFIX == tokens.TOKEN_PREFIX
    fields = Settings.model_fields
    assert store_module.REFUSED_FOR == fields["sign_in_lockout_minutes"].default * 60
    words = {10: "ten"}
    failures = fields["sign_in_failures"].default
    assert f"and {words[failures]} lock it" in " ".join(
        (rights.Rights.__doc__ or "").split()
    )
