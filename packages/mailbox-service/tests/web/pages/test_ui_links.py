"""No page links to one its reader may not open: every link of the UI is
followed as users with one group of rights each, with the rights that list
and do not open, and with a role."""

from __future__ import annotations

import html
import re

import pytest
from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import Grant, WebhookCreate
from benethos_mailbox_service.domain.rights.permissions import GROUPS, SERVICE_GROUPS

from ...conftest import ADMIN, browser_user
from ...ui_helpers import sign_in

pytestmark = pytest.mark.usefixtures("master_key")

ACCOUNT_GROUPS = [group for group in GROUPS if group not in SERVICE_GROUPS]
# A user of its own per case: its grants on the account, its service rights.
LISTS = ["list_users", "list_roles", "list_webhooks", "list_activity"]
KINDS: dict[str, tuple[list[str], list[str]]] = {
    **{
        f"account {group}": ([group], [])
        for group in GROUPS
        if group not in SERVICE_GROUPS
    },
    **{f"service {group}": ([], [group]) for group in SERVICE_GROUPS},
    "lists alone": (["list_accounts", "list_messages", "list_sends"], LISTS),
    "nothing": ([], []),
}
# What leads away from the pages, or is no page.
_NO_PAGE = re.compile(r"^(https?:|#|/ui/static|/ui/docs)")


def _links(page: str) -> set[str]:
    found = {
        html.unescape(href) for href in re.findall(r'<a [^>]*href="([^"]+)"', page)
    }
    return {link.split("#")[0] for link in found if not _NO_PAGE.match(link)}


def _dead(client: TestClient) -> dict[str, str]:
    """Every link from the overview on that answers an error, with the
    page that shows it."""
    seen = {"/ui"}
    queue = [("/ui", "the start")]
    dead: dict[str, str] = {}
    while queue and len(seen) < 150:
        path, shown_on = queue.pop(0)
        answer = client.get(path)
        if answer.status_code >= 400:
            dead[f"{shown_on} -> {path}"] = str(answer.status_code)
            continue
        if "text/html" not in answer.headers["content-type"]:
            continue
        for link in sorted(_links(answer.text) - seen):
            seen.add(link)
            queue.append((link, path))
    return dead


@pytest.mark.parametrize("kind", KINDS)
def test_no_link_leads_to_a_page_the_reader_may_not_open(
    app_client: TestClient, services: Services, account_id: str, kind: str
) -> None:
    services.vault.initialize()
    allow, service = KINDS[kind]
    grants = [Grant(accounts=[account_id], allow=allow)] if allow else []
    # Made with every right, for a webhook of its own, then narrowed.
    who = browser_user(services, *grants, service=["webhooks.manage"], name="walker")
    walker = services.auth.user_named("walker")
    assert walker is not None
    access = services.auth.access_of(walker.id)
    assert access is not None
    services.webhooks.create_webhook(
        access, WebhookCreate(url="https://a.example", events=["message.created"])
    )
    services.roles.create_role(ADMIN, "watcher", [], ["metrics"])
    services.users.update_user(ADMIN, walker.id, roles=["watcher"], service=service)
    # A record of the audit whose user is gone.
    gone = services.users.create_user(ADMIN, "gone", [], [], service=["users.manage"])
    maker = services.auth.access_of(gone.id)
    assert maker is not None
    services.users.create_user(maker, "made", [], [])
    services.repositories.users.delete(gone.id)
    sign_in(app_client, *who)
    assert _dead(app_client) == {}
