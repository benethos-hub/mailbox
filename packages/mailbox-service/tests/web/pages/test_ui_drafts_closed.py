"""Who may write drafts and not read mail in the drafts folder: a draft is
saved, listed without a link, and the UI says why it does not open."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant
from benethos_mailbox_service.web.pages.mailform import CLOSED

from ...conftest import browser_user
from ...ui_helpers import post, sign_in

BOTH = ["mail.read", "drafts"]


def _saved(
    client: TestClient, services: Services, account_id: str, grant: Grant
) -> tuple[str, str]:
    """A draft saved by a user with ``grant``: the page after it, and the
    address it is at."""
    sign_in(client, *browser_user(services, grant))
    page = post(
        client,
        f"/ui/accounts/{account_id}/compose",
        {"subject": "Later", "text": "x", "do": "save"},
    )
    assert page.status_code == 200, page.text
    assert "Draft saved." in page.text
    return page.text, page.url.path


@pytest.mark.parametrize(
    ("allow", "folders"),
    [(BOTH, ["inbox"]), (["drafts"], None), (["drafts"], ["inbox"])],
    ids=["other folders", "no mail", "neither"],
)
def test_the_draft_is_in_the_list_without_a_link(
    app_client: TestClient,
    services: Services,
    account_id: str,
    allow: list[str],
    folders: list[str] | None,
) -> None:
    grant = Grant(accounts=[account_id], allow=allow, folders=folders)
    page, path = _saved(app_client, services, account_id, grant)
    assert path == f"/ui/accounts/{account_id}/drafts"
    assert CLOSED in page and "Later" in page
    assert f'href="{path}/' not in page


@pytest.mark.parametrize("folders", [None, ["inbox", "drafts"]])
def test_whoever_reads_the_folder_opens_the_draft(
    app_client: TestClient,
    services: Services,
    account_id: str,
    folders: list[str] | None,
) -> None:
    grant = Grant(accounts=[account_id], allow=BOTH, folders=folders)
    page, path = _saved(app_client, services, account_id, grant)
    drafts = f"/ui/accounts/{account_id}/drafts"
    assert path.startswith(f"{drafts}/") and CLOSED not in page
    assert f'href="{path}' in app_client.get(drafts).text


def test_whoever_may_only_make_drafts_gets_a_new_form(
    app_client: TestClient, services: Services, account_id: str
) -> None:
    grant = Grant(accounts=[account_id], allow=["create_draft"])
    page, path = _saved(app_client, services, account_id, grant)
    assert path == f"/ui/accounts/{account_id}/compose" and CLOSED in page
