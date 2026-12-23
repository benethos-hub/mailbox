"""How an answer or a failure on the way is read: the error envelope,
answers that are not JSON or not of the shape the API describes, no
content, a service that cannot be reached or does not answer in time."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from benethos_mailbox_client import (
    ApiError,
    MailboxError,
    ServiceTimeoutError,
    ServiceUnavailableError,
)
from benethos_mailbox_client.answers import translated


async def test_error_envelope_becomes_api_error(make_client: Callable) -> None:
    client = make_client(
        lambda _: httpx.Response(
            404, json={"error": {"code": "not_found", "message": "gone"}}
        )
    )
    with pytest.raises(ApiError, match=r"gone \(not_found, HTTP 404\)") as caught:
        await client.request("GET", "/v1/accounts/x")
    assert (caught.value.status, caught.value.code) == (404, "not_found")
    assert caught.value.message == "gone"


async def test_unexpected_error_body(make_client: Callable) -> None:
    client = make_client(lambda _: httpx.Response(500, text="boom"))
    with pytest.raises(ApiError) as exc:
        await client.request("GET", "/v1/accounts")
    assert exc.value.code == "unexpected_response"


async def test_a_validation_failure_names_what_was_wrong(make_client: Callable) -> None:
    client = make_client(
        lambda _: httpx.Response(
            422,
            json={
                "detail": [
                    {"type": "missing", "loc": ["body", "to"], "msg": "Field required"},
                    {"type": "x", "loc": ["query", "limit"], "msg": "too big"},
                ]
            },
        )
    )
    with pytest.raises(ApiError, match=r"to: Field required; query.limit: too big"):
        await client.request("POST", "/v1/accounts/x/send", json={})


async def test_an_answer_that_is_not_json(make_client: Callable) -> None:
    client = make_client(lambda _: httpx.Response(200, text="<html>proxy</html>"))
    with pytest.raises(ApiError, match="not JSON"):
        await client.request("GET", "/v1/accounts")


@pytest.mark.parametrize(
    "body",
    [
        {"accounts": [{"email": "a@example.org"}]},  # no id
        {"accounts": "all"},
        [],
    ],
)
async def test_an_answer_of_another_shape(make_client: Callable, body: object) -> None:
    client = make_client(lambda _: httpx.Response(200, json=body))
    with pytest.raises(ApiError) as exc:
        await client.get_me()
    assert exc.value.code == "unexpected_response"
    assert exc.value.status == 200


async def test_no_content(make_client: Callable) -> None:
    client = make_client(lambda _: httpx.Response(204))
    assert await client.request("DELETE", "/v1/accounts/x") is None


async def test_unreachable_service_says_what_to_do(make_client: Callable) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = make_client(handler)
    with pytest.raises(ServiceUnavailableError, match="benethos-mailbox-service serve"):
        await client.request("GET", "/v1/accounts")
    with pytest.raises(ServiceUnavailableError):
        await client.get_attachment("acc_1", "msg_1", "att_0", max_bytes=10)


async def test_a_slow_answer_is_no_unreachable_service(make_client: Callable) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    client = make_client(handler)
    with pytest.raises(ServiceTimeoutError, match="did not answer within 30 s"):
        await client.request("GET", "/v1/messages")
    with pytest.raises(ServiceTimeoutError, match="within 120 s"):
        await client.get_attachment("acc_1", "msg_1", "att_0", max_bytes=10)


async def test_a_connection_that_times_out_is_unreachable(
    make_client: Callable,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("no answer", request=request)

    client = make_client(handler)
    with pytest.raises(ServiceUnavailableError, match="not reachable"):
        await client.request("GET", "/v1/accounts")


async def test_an_answer_that_cannot_be_decoded(make_client: Callable) -> None:
    """A body that is not what its Content-Encoding says, as a proxy in
    between may send, is an ApiError like any unexpected answer, not
    httpx's own error."""
    gzip = {"Content-Encoding": "gzip"}
    client = make_client(lambda _: httpx.Response(200, headers=gzip, content=b"{}"))
    with pytest.raises(ApiError) as raised:
        await client.get_me()
    assert raised.value.code == "unexpected_response"
    with pytest.raises(ApiError, match="unexpected_response"):
        await client.get_attachment("acc_1", "msg_1", "att_0", max_bytes=10)


async def test_a_request_that_fits_into_no_url_is_a_wrong_argument(
    make_client: Callable,
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    client, long = make_client(handler), "x" * 70_000
    for asked in (
        client.list_messages("acc_1", text=long),
        client.get_message("acc_1", long),
        client.get_attachment("acc_1", "msg_1", long, max_bytes=10),
        client.request("GET", f"/v1/{long}"),
    ):
        with pytest.raises(ValueError, match="too long for a URL") as raised:
            await asked
        assert "xxx" not in str(raised.value)
    assert seen == []


async def test_every_error_is_a_mailbox_error(make_client: Callable) -> None:
    client = make_client(lambda _: httpx.Response(500, text="boom"))
    with pytest.raises(MailboxError):
        await client.get_me()


async def test_a_service_not_available_says_how_long_to_wait(
    make_client: Callable,
) -> None:
    """The service answers 503 while it cannot reach its database."""
    client = make_client(
        lambda _: httpx.Response(
            503,
            headers={"Retry-After": "4"},
            json={
                "error": {
                    "code": "service_unavailable",
                    "message": "the service is not available at the moment",
                }
            },
        )
    )
    with pytest.raises(ApiError) as caught:
        await client.request("GET", "/v1/accounts")
    assert (caught.value.status, caught.value.code) == (503, "service_unavailable")
    assert caught.value.retry_after == 4


@pytest.mark.parametrize(
    ("status", "headers", "wait"),
    [
        (429, {"Retry-After": "7"}, 7),
        (429, {}, None),
        (409, {}, None),
    ],
)
async def test_a_limit_says_how_long_to_wait(
    make_client: Callable, status: int, headers: dict[str, str], wait: int | None
) -> None:
    client = make_client(
        lambda _: httpx.Response(
            status,
            headers=headers,
            json={"error": {"code": "rate_limited", "message": "slow down"}},
        )
    )
    with pytest.raises(ApiError) as caught:
        await client.request("GET", "/v1/accounts")
    assert caught.value.retry_after == wait


def _request(failing: Exception | None) -> None:
    """A request inside ``translated``, which fails with ``failing``."""
    if failing is not None:
        raise failing


def test_translated_names_a_failure_on_the_way() -> None:
    with pytest.raises(ServiceUnavailableError, match="http://127.0.0.1:9"):
        with translated("http://127.0.0.1:9", 30):
            _request(httpx.ConnectError("refused"))


def test_translated_names_an_answer_it_could_not_read() -> None:
    with pytest.raises(ApiError) as raised:
        with translated("http://127.0.0.1:9", 30):
            _request(httpx.DecodingError("bad gzip"))
    assert (raised.value.status, raised.value.code) == (502, "unexpected_response")
    assert raised.value.message == "the answer could not be read"


def test_translated_lets_the_clients_own_errors_pass() -> None:
    with pytest.raises(ApiError, match="gone"):
        with translated("http://127.0.0.1:9", 30):
            _request(ApiError(404, "not_found", "gone"))


def test_translated_lets_an_answer_through() -> None:
    with translated("http://127.0.0.1:9", 30):
        _request(None)


@pytest.mark.parametrize("status", [302, 304])
async def test_a_redirect_is_no_answer(make_client: Callable, status: int) -> None:
    """A gateway in front of the service sends an ended session to its
    sign-in: its page is no attachment and no mail."""
    client = make_client(
        lambda _: httpx.Response(
            status, headers={"Location": "/sign-in"}, content=b"<html>sign in"
        )
    )
    for asked in (
        client.get_attachment("acc_1", "msg_1", "att_0", max_bytes=100),
        client.get_message_raw("acc_1", "msg_1"),
        client.get_metrics(),
        client.get_me(),
    ):
        with pytest.raises(ApiError) as raised:
            await asked
        assert raised.value.status == status
        assert raised.value.code == "unexpected_response"


async def test_a_write_not_answered_in_time_may_be_done(make_client: Callable) -> None:
    """Nobody is told to change it: a send changed is another send."""
    waited: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        waited.append(request.extensions["timeout"]["read"])
        raise httpx.ReadTimeout("slow", request=request)

    client = make_client(handler)
    for asked in (
        client.send_message("acc_1", {"text": "Hi"}, "key-1"),
        client.send_draft("acc_1", "drf_1", "key-1"),
        client.create_draft("acc_1", {"text": "Hi"}),
        client.request("DELETE", "/v1/accounts/x"),
    ):
        with pytest.raises(ServiceTimeoutError) as raised:
            await asked
        said = str(raised.value)
        assert "within 120 s" in said and "with the same arguments" in said
        assert "narrower" not in said
        assert raised.value.may_be_done
    with pytest.raises(ServiceTimeoutError, match="narrower") as raised:
        await client.get_me()
    assert not raised.value.may_be_done
    assert waited == [120, 120, 120, 120, 30]


@pytest.mark.parametrize("status", [429, 502, 503])
async def test_a_gateway_says_how_long_to_wait_too(
    make_client: Callable, status: int
) -> None:
    client = make_client(
        lambda _: httpx.Response(
            status, headers={"Retry-After": "30"}, text="try again later"
        )
    )
    with pytest.raises(ApiError) as caught:
        await client.get_me()
    assert (caught.value.code, caught.value.retry_after) == ("unexpected_response", 30)


@pytest.mark.parametrize("wait", ["\u00b2".encode("latin-1"), b"9" * 5000, b"-1", b""])
async def test_a_wait_that_is_no_number_is_none(
    make_client: Callable, wait: bytes
) -> None:
    client = make_client(
        lambda _: httpx.Response(429, headers=[(b"Retry-After", wait)], text="slow")
    )
    with pytest.raises(ApiError) as caught:
        await client.get_me()
    assert caught.value.retry_after is None


async def test_an_answer_of_a_stranger_is_still_a_mailbox_error(
    make_client: Callable,
) -> None:
    detail = {"detail": [{"loc": 7, "msg": "no list"}, "no object"]}
    client = make_client(lambda _: httpx.Response(422, json=detail))
    with pytest.raises(ApiError, match="no list"):
        await client.get_me()
    client = make_client(lambda _: httpx.Response(200, content=b"\xff\xfe"))
    with pytest.raises(ApiError) as raised:
        await client.get_metrics()
    assert raised.value.code == "unexpected_response"


BROKEN = [httpx.ReadError, httpx.RemoteProtocolError, httpx.WriteError]
NEVER_SENT = [
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.PoolTimeout,
    httpx.ProxyError,
]


def _failing(failure: type[httpx.TransportError]) -> Callable:
    def handler(request: httpx.Request) -> httpx.Response:
        raise failure("away", request=request)

    return handler


@pytest.mark.parametrize("failure", BROKEN)
async def test_a_write_whose_connection_breaks_may_be_done(
    make_client: Callable, failure: type[httpx.TransportError]
) -> None:
    """The request went out, so the mail may have too."""
    client = make_client(_failing(failure))
    for asked in (
        client.send_message("acc_1", {"text": "Hi"}, "key-1"),
        client.delete_message("acc_1", "msg_1"),
    ):
        with pytest.raises(ServiceUnavailableError, match="with the same") as raised:
            await asked
        assert raised.value.may_be_done
        assert "serve" not in str(raised.value)
    # A call that reads is made again, and nobody starts a service that runs.
    with pytest.raises(ServiceUnavailableError, match="before it answered w") as raised:
        await client.get_me()
    assert not raised.value.may_be_done
    assert "Start it" not in str(raised.value)


async def test_a_client_with_no_connection_free_blames_no_request(
    make_client: Callable,
) -> None:
    client = make_client(_failing(httpx.PoolTimeout))
    for asked in (
        client.get_me(),
        client.send_message("acc_1", {"text": "Hi"}, "key-1"),
    ):
        with pytest.raises(ServiceTimeoutError, match="is in use") as raised:
            await asked
        assert not raised.value.may_be_done
        assert "narrower" not in str(raised.value)


@pytest.mark.parametrize("failure", NEVER_SENT)
async def test_a_write_that_never_went_out_is_not_done(
    make_client: Callable, failure: type[httpx.TransportError]
) -> None:
    client = make_client(_failing(failure))
    with pytest.raises(MailboxError) as raised:
        await client.send_message("acc_1", {"text": "Hi"}, "key-1")
    assert not raised.value.may_be_done
    assert "may have been done" not in str(raised.value)


@pytest.mark.parametrize("status", [500, 502, 503, 504])
async def test_a_gateway_that_gave_up_on_a_write(
    make_client: Callable, status: int
) -> None:
    client = make_client(lambda _: httpx.Response(status, text="<html>"))
    with pytest.raises(ApiError, match="with the same arguments") as raised:
        await client.send_message("acc_1", {"text": "Hi"}, "key-1")
    assert (raised.value.status, raised.value.code) == (status, "unexpected_response")
    assert raised.value.may_be_done
    with pytest.raises(ApiError) as raised:
        await client.get_me()
    assert not raised.value.may_be_done


async def test_a_write_whose_answer_cannot_be_read_may_be_done(
    make_client: Callable,
) -> None:
    gzip = {"Content-Encoding": "gzip"}
    for response in (
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json=[]),
        httpx.Response(200, headers=gzip, stream=httpx.ByteStream(b"{}")),
    ):
        client = make_client(lambda _, response=response: response)
        with pytest.raises(ApiError) as raised:
            await client.send_message("acc_1", {"text": "Hi"}, "key-1")
        assert raised.value.may_be_done


async def test_what_the_service_refused_was_not_done(make_client: Callable) -> None:
    error = {"error": {"code": "service_unavailable", "message": "not now"}}
    for status, body in ((503, error), (422, {"detail": []}), (413, None)):
        client = make_client(
            lambda _, status=status, body=body: httpx.Response(status, json=body)
        )
        with pytest.raises(ApiError) as raised:
            await client.send_message("acc_1", {"text": "Hi"}, "key-1")
        assert not raised.value.may_be_done


async def test_a_post_that_reads_is_never_done(make_client: Callable) -> None:
    client = make_client(_failing(httpx.ReadTimeout))
    for asked in (
        client.get_message_summaries("acc_1", ["msg_1"]),
        client.discover_account("me@example.com"),
    ):
        with pytest.raises(ServiceTimeoutError, match="30 s. Try a narrower") as raised:
            await asked
        assert not raised.value.may_be_done


@pytest.mark.parametrize("status", [200, 500])
async def test_json_nested_too_deep_is_no_answer(
    make_client: Callable, status: int
) -> None:
    """The parser raises a ``RecursionError`` on some systems."""
    deep = b"[" * 1_000_000
    client = make_client(lambda _: httpx.Response(status, content=deep))
    for asked in (client.get_me(), client.delete_message("acc_1", "msg_1")):
        with pytest.raises(ApiError) as raised:
            await asked
        assert raised.value.code == "unexpected_response"
        assert raised.value.status == status
