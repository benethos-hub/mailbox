"""A group of ticks is named for a screen reader: it stands in an element
of the role group, named by the label of its field, and the chip of a
filter says what it removes (docs/mailbox-service/UI.md 8)."""

from __future__ import annotations

import re
from html.parser import HTMLParser

from fastapi.testclient import TestClient

from benethos_mailbox_service.assembly import Services
from benethos_mailbox_service.data.models import ProviderType

from ...conftest import ADMIN, browser_admin, create_account
from ...ui_helpers import queue_mail, sign_in
from .page_walk_helpers import walked_from


class _Groups(HTMLParser):
    """The tick groups of a page that no named group holds, and the ids
    and their texts."""

    def __init__(self) -> None:
        super().__init__()
        self.open: list[dict[str, str | None]] = []
        self.ids: set[str] = set()
        self.unnamed = 0
        self.names: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if found.get("id"):
            self.ids.add(str(found["id"]))
        classes = str(found.get("class") or "").split()
        named = [
            a
            for a in self.open
            if a.get("role") == "group" or a.get("tag") == "fieldset"
        ]
        if tag == "input" and found.get("type") in ("checkbox", "radio"):
            # Under a label that names no field: the question of the choice.
            if any("asks" in a for a in self.open) and not named:
                self.unnamed += 1
        if tag in ("input", "br", "img", "meta", "link"):
            return
        if tag == "span" and "label" in classes and self.open:
            self.open[-1]["asks"] = "1"
        if "checks" in classes and found.get("role") != "group" and not named:
            self.unnamed += 1
        if found.get("role") == "group" and found.get("aria-labelledby"):
            self.names.extend(str(found["aria-labelledby"]).split())
        self.open.append({**found, "tag": tag})

    def handle_endtag(self, tag: str) -> None:
        if not any(kept["tag"] == tag for kept in self.open):
            return
        while self.open:
            if self.open.pop()["tag"] == tag:
                break


def _held(page: str) -> _Groups:
    groups = _Groups()
    groups.feed(page)
    return groups


def test_every_group_of_ticks_is_named(
    app_client: TestClient, services: Services
) -> None:
    create_account(services.accounts, ProviderType.MEMORY, "me@example.com")
    anna = services.users.create_user(ADMIN, "anna", [], [])
    sign_in(app_client, *browser_admin(services))
    walk = walked_from(app_client, "/ui")
    named = 0
    for path, page in walk.pages.items():
        groups = _held(page)
        assert groups.unnamed == 0, path
        assert set(groups.names) <= groups.ids, path
        named += len(groups.names)
    # The editors of rights and a webhook, the filters of a list.
    pages = {"/ui/users/new", "/ui/roles/new", "/ui/mail", f"/ui/users/{anna.id}"}
    assert pages <= set(walk.pages)
    assert named > 10


def test_no_column_of_a_table_is_without_a_name(
    app_client: TestClient, services: Services
) -> None:
    account = create_account(services.accounts, ProviderType.MEMORY, "me@example.com")
    sign_in(app_client, *browser_admin(services))
    queue_mail(app_client, account.id)
    walk = walked_from(app_client, "/ui", f"/ui/accounts/{account.id}/outbox")
    heads = 0
    for path, page in walk.pages.items():
        for head in re.findall(r"<th\b[^>]*>(.*?)</th>", page, re.S):
            heads += 1
            named = re.sub(r"<[^>]+>", "", head).strip() or "aria-label=" in head
            assert named, path
    assert heads > 30
    outbox = walk.pages[f"/ui/accounts/{account.id}/outbox"]
    assert 'aria-label="Cancel the send to ' in outbox
    assert f'aria-label="Everything about {account.id[:16]}"' in walk.pages["/ui/audit"]


def test_a_chip_says_which_filter_it_removes(
    app_client: TestClient, services: Services
) -> None:
    sign_in(app_client, *browser_admin(services))
    page = app_client.get("/ui/accounts?provider=memory").text
    assert 'aria-label="Remove the filter Provider: Memory"' in page
    assert '<div class="chips" role="group" aria-label="Active filters">' in page
