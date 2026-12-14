"""Where the API documentation went: /docs leads to the page of the UI,
the OpenAPI document is at /v1/openapi.json for a caller with a token,
and the framework's open document and pages are gone."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.assembly.web import openapi_json

from ...conftest import bearer_for


def test_the_old_address_leads_to_the_page_of_the_ui(app_client: TestClient) -> None:
    answer = app_client.get("/docs", follow_redirects=False)
    assert answer.status_code == 307
    assert answer.headers["location"] == "/ui/docs"


def test_the_document_asks_for_a_token(
    app_client: TestClient, services: Services
) -> None:
    bearer_for(services)  # A service with a user in it, not one to set up.
    answer = app_client.get("/v1/openapi.json")
    assert answer.status_code == 401
    assert answer.json()["error"]["code"] == "unauthorized"


def test_any_token_reads_the_document(
    app_client: TestClient, services: Services
) -> None:
    answer = app_client.get("/v1/openapi.json", headers=bearer_for(services))
    assert answer.status_code == 200
    assert answer.json() == json.loads(openapi_json())


def test_the_document_is_not_in_itself() -> None:
    document = json.loads(openapi_json())
    assert "/v1/openapi.json" not in document["paths"]
    assert "/docs" not in document["paths"]


def test_the_frameworks_open_document_is_gone(app_client: TestClient) -> None:
    answer = app_client.get("/openapi.json")
    assert answer.status_code == 404
    assert answer.json()["error"]["code"] == "not_found"


def test_the_frameworks_redirect_of_the_page_is_gone(app_client: TestClient) -> None:
    assert app_client.get("/docs/oauth2-redirect").status_code == 404


def test_there_is_no_second_documentation_page(app_client: TestClient) -> None:
    answer = app_client.get("/redoc")
    assert answer.status_code == 404
    assert answer.json()["error"]["code"] == "not_found"
