"""The settings that apply through the API (`GET /v1/settings`)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from benethos_mailbox_service.assembly import Services, build_services, create_app
from benethos_mailbox_service.config import Settings

from ...conftest import CHEAP, admin_bearer, bearer_for

# What stands in for a client secret here, never in an answer.
NEVER_SHOWN = "never-shown-in-an-answer"


@pytest.fixture
def named() -> TestClient:
    """A service with a setting and a secret named outside, and the
    admin's token."""
    settings = Settings(
        storage="memory",
        audit_days=30,
        oauth_google_client_id="client.example.org",
        oauth_google_client_secret=SecretStr(NEVER_SHOWN),
    )
    services = build_services(settings, password_hasher=CHEAP)
    app = create_app(settings, services)
    return TestClient(app, headers=admin_bearer(services))


def _setting(body: dict[str, Any], name: str) -> dict[str, Any]:
    for group in body["groups"]:
        for setting in group["settings"]:
            if setting["name"] == name:
                found: dict[str, Any] = setting
                return found
    raise AssertionError(f"{name} not listed")


def test_the_groups_with_values_and_where_they_come_from(named: TestClient) -> None:
    answer = named.get("/v1/settings")
    assert answer.status_code == 200
    body = answer.json()
    assert [group["name"] for group in body["groups"]] == [
        "sign_in",
        "requests",
        "mail",
        "retention",
        "delivery",
        "sync",
        "accounts",
        "connect",
        "installation",
    ]
    assert body["source"] == "database"
    assert body["groups"][3]["description"] == "How long the service keeps its records."
    audit = _setting(body, "audit_days")
    assert (audit["value"], audit["origin"], audit["type"]) == (
        30,
        "outside",
        "integer",
    )
    assert audit["variable"] == "MAILBOX_SERVICE_AUDIT_DAYS"
    assert audit["minimum"] == 0
    changes = _setting(body, "changes_days")
    assert (changes["value"], changes["origin"]) == (7, "default")


def test_a_secret_says_it_is_set_and_nothing_more(named: TestClient) -> None:
    answer = named.get("/v1/settings")
    secret = _setting(answer.json(), "oauth_google_client_secret")
    assert secret["type"] == "secret"
    assert (secret["value"], secret["set"], secret["origin"]) == (None, True, "outside")
    assert NEVER_SHOWN not in answer.text


def test_what_is_read_at_the_start_is_not_listed(client: TestClient) -> None:
    text = client.get("/v1/settings").text
    for name in ("master_key", "database_url", "key_file", "data_dir", "storage"):
        assert f'"name":"{name}"' not in text


def test_the_right_of_its_own_is_enough(client: TestClient, services: Services) -> None:
    headers = bearer_for(services, service=["settings.manage"])
    assert client.get("/v1/settings", headers=headers).status_code == 200


def test_another_right_of_the_service_is_not(
    client: TestClient, services: Services
) -> None:
    headers = bearer_for(services, service=["metrics", "users.manage"])
    answer = client.get("/v1/settings", headers=headers)
    assert answer.status_code == 403
    assert answer.json()["error"]["code"] == "forbidden"


def test_a_setting_says_whether_it_changes_while_the_service_runs(
    named: TestClient,
) -> None:
    body = named.get("/v1/settings").json()
    loopback = _setting(body, "connect_loopback")
    assert (loopback["changeable"], loopback["at_start"]) == (True, False)
    assert loopback["configured"] is None
    audit = _setting(body, "audit_days")
    assert (audit["changeable"], audit["at_start"]) == (True, False)
    client_id = _setting(body, "oauth_google_client_id")
    assert (client_id["changeable"], client_id["at_start"]) == (False, False)
    public = _setting(body, "public_url")
    assert (public["changeable"], public["at_start"]) == (False, True)
    resources = _setting(body, "connect_resources")
    assert resources["fixed"] == []
