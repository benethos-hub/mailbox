"""The request a call makes: what stays out of it, how an id is quoted
in its path, and what its repr leaves out."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from benethos_mailbox_client import endpoints
from benethos_mailbox_client.errors import ConfigurationError


async def test_none_stays_out_of_a_request(make_client: Callable) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    client = make_client(handler)
    await client.request(
        "POST", "/v1/x", params={"a": 1, "b": None}, json={"c": None, "d": 2}
    )
    assert dict(seen[0].url.params) == {"a": "1"}
    assert seen[0].content == b'{"d":2}'


@pytest.mark.parametrize(
    "path",
    ["https://evil.example/collect", "http://evil.example/x", "//evil.example/x"],
)
async def test_a_request_to_another_host_is_refused(
    make_client: Callable, path: str
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    client = make_client(handler)
    with pytest.raises(ConfigurationError) as refused:
        await client.request("GET", path)
    assert "evil" not in str(refused.value)
    assert seen == []


async def test_ids_are_quoted_in_paths(make_client: Callable) -> None:
    """An id may come from anyone: it must not carry a path of its own."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "x"})

    client = make_client(handler)
    await client.get_message("acc_1", "../users")
    assert seen[0].url.raw_path == b"/v1/accounts/acc_1/messages/..%2Fusers"


def test_the_repr_of_a_call_leaves_out_its_body_and_headers() -> None:
    made = endpoints.create_account(
        "imap", "me@example.org", credentials={"password": "pw_SECRET"}
    )
    assert made.json is not None and made.json["credentials"]["password"] == "pw_SECRET"
    assert "pw_SECRET" not in repr(made)
    sent = endpoints.send_draft("acc_1", "drf_1", "key_SECRET")
    assert "key_SECRET" not in repr(sent)


@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("delete_draft", ("acc_1", "..")),
        ("delete_draft", ("acc_1", ".")),
        ("delete_draft", ("acc_1", "")),
        ("cancel_send", ("acc_1", "..")),
        ("cancel_send", ("acc_1", ".")),
        ("get_message", ("..", "msg_1")),
    ],
)
async def test_an_id_that_names_another_path_is_refused(
    make_client: Callable, method: str, args: tuple[str, ...]
) -> None:
    """Quoting leaves ``.`` and ``..`` as they are and the URL drops them,
    so ``..`` as a draft's id would name the account: no request at all."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    client = make_client(handler)
    with pytest.raises(ValueError, match="an id is never empty"):
        await getattr(client, method)(*args)
    assert seen == []


async def test_a_folder_named_dot_dot_is_refused_too(make_client: Callable) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    with pytest.raises(ValueError):
        await make_client(handler).update_folder("acc_1", "..", name="x")
    assert seen == []


async def test_a_query_written_into_the_path_arrives(make_client: Callable) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    client = make_client(handler)
    await client.request("GET", "/v1/x?limit=5")
    assert seen[0].url.raw_path == b"/v1/x?limit=5"


async def test_a_path_with_a_control_character_is_refused(
    make_client: Callable,
) -> None:
    client = make_client(lambda _: httpx.Response(200, json={}))
    for path in ("/\t/x", "/v1/x\x7f"):
        with pytest.raises(ConfigurationError, match="no control character"):
            await client.request("GET", path)
