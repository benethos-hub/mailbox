"""The refusals the framework makes itself, in the envelope of the API.
Their code comes from the reason phrase of the running Python, so each
one a client can switch on is held here."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize("method", ["PUT", "HEAD", "OPTIONS"])
def test_a_method_the_path_does_not_take(client: TestClient, method: str) -> None:
    answer = client.request(method, "/v1/me", headers={"Origin": "https://a.example"})
    assert answer.status_code == 405
    assert answer.headers["allow"] == "GET"
    # The API is for programs: no page of another origin reads it.
    assert not [h for h in answer.headers if h.startswith("access-control-")]
    if method != "HEAD":
        assert answer.json() == {
            "error": {"code": "method_not_allowed", "message": "Method Not Allowed"}
        }


def test_a_body_that_is_no_text(client: TestClient) -> None:
    answer = client.post(
        "/v1/accounts",
        content=b'{"email":"\xff"}',
        headers={"Content-Type": "application/json"},
    )
    assert answer.status_code == 400
    assert answer.json() == {
        "error": {
            "code": "bad_request",
            "message": "There was an error parsing the body",
        }
    }


def test_a_path_there_is_not(client: TestClient) -> None:
    answer = client.get("/v1/nothing")
    assert answer.status_code == 404
    assert answer.json()["error"]["code"] == "not_found"
