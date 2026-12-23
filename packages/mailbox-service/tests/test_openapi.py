"""The OpenAPI document is part of the contract, so it is checked in and guarded."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import create_app, openapi_json
from benethos_mailbox_service.cli import main
from benethos_mailbox_service.data.models import MessageFilter
from benethos_mailbox_service.domain.rights import permissions
from benethos_mailbox_service.web import search
from benethos_mailbox_service.web.api import PREFIX as API_PREFIX

from .conftest import METHODS
from .source_helpers import REPOSITORY

COMMITTED = REPOSITORY / "docs" / "mailbox-service" / "openapi.json"


def _operations() -> list[tuple[str, dict[str, Any]]]:
    schema = create_app().openapi()
    return [
        (path, op)
        for path, ops in schema["paths"].items()
        for method, op in ops.items()
        if method in METHODS
    ]


def test_committed_document_is_current() -> None:
    assert COMMITTED.read_text(encoding="utf-8") == openapi_json(), (
        "docs/mailbox-service/openapi.json is stale, regenerate it with "
        "`uv run benethos-mailbox-service openapi > docs/mailbox-service/openapi.json`"
    )


def test_version_is_3_1() -> None:
    assert create_app().openapi()["openapi"].startswith("3.1")


def test_operation_ids_are_unique_snake_case() -> None:
    ids = [op["operationId"] for _, op in _operations()]
    assert len(ids) == len(set(ids))
    assert all(i.isidentifier() and i == i.lower() for i in ids)


def test_protected_routes_declare_bearer_and_errors() -> None:
    """Every protected route names the errors the web layer, the store
    and the authorization server of connected apps can answer. A record
    answers 404 and 409 as well, a route that asks a provider 501, and
    the rest declares neither."""
    common = {"400", "401", "403", "413", "429", "500", "502", "503"}
    for path, op in _operations():
        if not path.startswith(API_PREFIX):
            continue
        if op["x-permission"] == permissions.LINK:
            # Its secret is the credential, and it answers one 404, or 502
            # where the mail server failed and 503 where the database is
            # away, and the link holds.
            assert "security" not in op, path
            assert set(op["responses"]) - {"422"} == {"200", "404", "502", "503"}, path
            continue
        assert op["security"] == [{"bearerAuth": []}], path
        declared = set(op["responses"])
        assert common <= declared, path
        if path in (f"{API_PREFIX}/me", f"{API_PREFIX}/permissions"):
            assert not declared & {"404", "409", "501"}, path
        elif path.startswith((f"{API_PREFIX}/users", f"{API_PREFIX}/roles")):
            assert {"404", "409"} <= declared, path
            assert "501" not in declared, path
        elif path.startswith(f"{API_PREFIX}/accounts"):
            assert {"404", "409", "501"} <= declared, path


def test_every_paged_list_is_described() -> None:
    schemas = create_app().openapi()["components"]["schemas"]
    paged = 0
    for path, op in _operations():
        answer = op["responses"].get("200", {}).get("content", {})
        ref = answer.get("application/json", {}).get("schema", {}).get("$ref", "")
        if "next_cursor" in schemas.get(ref.split("/")[-1], {}).get("properties", {}):
            paged += 1
            assert op.get("description"), path
    assert paged > 8


def test_the_list_across_accounts_says_how_its_cursor_ends() -> None:
    """It is the one cursor the service keeps, so it ends by itself."""
    listing = create_app().openapi()["paths"][f"{API_PREFIX}/messages"]["get"]
    said = " ".join(listing["description"].split())
    for fact in ('"invalid cursor"', "`400`", "or none", "newest first"):
        assert fact in said
    cursor = next(p for p in listing["parameters"] if p["name"] == "cursor")
    assert "for a day after its last use" in cursor["description"]


def test_the_search_form_uses_the_query_names_of_the_api() -> None:
    """The UI's search (web.search) and the API's query parameters name
    the same filter fields, so a search reads the same in both."""
    listing = create_app().openapi()["paths"][f"{API_PREFIX}/messages"]["get"]
    query = {p["name"] for p in listing["parameters"] if p["in"] == "query"}
    assert set(search.FIELDS) | set(search.FLAGS) <= query
    filtered = set(search.FIELDS.values()) | set(search.FLAGS)
    assert filtered == set(MessageFilter.model_fields)


# Each list of the UI with a filter bar, the API's list of the same records,
# the filters only the UI has: the account of a page across accounts,
# where the API has a path per account, and API only, which is
# `ui_sign_in=false`. Last its search, asked so the bar shows also over
# a list that is empty (docs/mailbox-service/ui/pages.md 4.1).
FILTERED_LISTS = [
    ("/ui/sends", "/sends", {"account"}, "recipient"),
    ("/ui/audit", "/audit", set(), "record"),
    ("/ui/users", "/users", {"api_only"}, "name"),
    ("/ui/accounts", "/accounts", set(), "address"),
    ("/ui/webhooks", "/webhooks", set(), "url"),
]


@pytest.mark.parametrize(("page", "path", "ui_only", "search"), FILTERED_LISTS)
def test_the_filter_bars_use_the_query_names_of_the_api(
    ui: TestClient, page: str, path: str, ui_only: set[str], search: str
) -> None:
    """A filter reads the same in the UI's URL and at the API."""
    html = ui.get(f"{page}?{search}=x").text
    form = re.search(r'<form class="filter-bar".*?</form>', html, re.DOTALL)
    assert form is not None, page
    names = set(re.findall(r'name="([a-z_]+)"', form.group(0)))
    listing = create_app().openapi()["paths"][f"{API_PREFIX}{path}"]["get"]
    query = {p["name"] for p in listing["parameters"] if p["in"] == "query"}
    assert names - ui_only <= query, page
    assert ui_only.isdisjoint(query), page


def test_cli_prints_the_document(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["openapi"]) == 0
    assert capsys.readouterr().out == openapi_json()


def test_the_document_reads_no_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A value the start would refuse ends no command that needs none."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MAILBOX_SERVICE_PORT", "99999")
    assert main(["openapi"]) == 0
    assert capsys.readouterr().out == COMMITTED.read_text(encoding="utf-8")
